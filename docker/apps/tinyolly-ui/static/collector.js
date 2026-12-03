import { escapeHtml } from './utils.js';

/**
 * Collector Module - Manages OTel Collector configuration via OpAMP
 */

// Templates loaded from API
let availableTemplates = [];
// currentConfig holds the ACTUAL running config from the collector (via OpAMP)
// This is used for diff comparison - NOT the editor content
let currentConfig = '';
let effectiveConfig = '';   // the collector's report, every default filled in
let writtenDraft = null;    // editor content while the defaults view is shown
const SOURCE_NOTES = {
    'base': 'Base config file, as written.',
    'base+applied': 'Base config with your applied changes merged in.',
    'effective': 'Written config unknown: showing the collector report, including defaults.'
};

/** Leave the read-only defaults view before anything reads or replaces the editor. */
function leaveDefaultsView() {
    const toggle = document.getElementById('collector-show-defaults');
    if (toggle && toggle.checked) {
        toggle.checked = false;
        toggleConfigDefaults(false);
    }
}
// Flag to track if we've fetched the running config
let runningConfigLoaded = false;

/**
 * Initialize the collector tab
 */
// Track if collector has been initialized to avoid re-initializing
let collectorInitialized = false;

export async function initCollector() {
    const editor = document.getElementById('collector-config-editor');
    if (editor) {
        // Add tab key support for indentation (only once)
        if (!collectorInitialized) {
            editor.addEventListener('keydown', handleEditorKeydown);
            // Add real-time validation
            editor.addEventListener('input', debounce(() => validateConfig(), 500));
            // Add line numbers and scrolling support
            editor.addEventListener('input', updateLineNumbers);
            editor.addEventListener('scroll', syncEditorScroll);
            // Initial render
            updateLineNumbers();
            collectorInitialized = true;
        }
    }

    // Load templates from API
    await loadTemplates();

    // Load the current running config into the editor
    await loadCollectorConfig();
}

/**
 * Fetch the actual running config from the collector via OpAMP
 * This is stored separately from the editor content for diff comparison
 */
async function fetchRunningConfig() {
    try {
        const response = await fetch('/api/opamp/config');
        if (response.ok) {
            const data = await response.json();
            if (data.config) {
                currentConfig = data.config;
                runningConfigLoaded = true;
                console.log('Fetched running config from collector');
            }
        }
    } catch (error) {
        console.error('Error fetching running config:', error);
    }
}

/**
 * Load templates from API and render template cards
 */
async function loadTemplates() {
    const templatesGrid = document.querySelector('.templates-grid');
    if (!templatesGrid) return;

    try {
        const response = await fetch('/api/opamp/templates');
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();
        availableTemplates = data.templates || [];

        if (availableTemplates.length === 0) {
            templatesGrid.innerHTML = '<div class="empty-state">No templates available</div>';
            return;
        }

        // Render template cards - compact single line format
        templatesGrid.innerHTML = availableTemplates.map(template => {
            // Truncate description to keep it short
            let shortDesc = template.description || '';
            if (shortDesc.length > 50) {
                shortDesc = shortDesc.substring(0, 47) + '...';
            }
            return `
            <div class="template-card" data-template-id="${escapeHtml(template.id)}">
                <h4>${escapeHtml(template.name)}</h4>
                <p class="template-desc">${escapeHtml(shortDesc)}</p>
            </div>
        `;
        }).join('');
        templatesGrid.querySelectorAll('.template-card').forEach(card => {
            card.addEventListener('click', () => loadTemplate(card.dataset.templateId));
        });

    } catch (error) {
        console.error('Error loading templates:', error);
        templatesGrid.innerHTML = '<div class="empty-state">Failed to load templates</div>';
    }
}

/**
 * Handle keydown events in the editor for tab support
 */
function handleEditorKeydown(e) {
    if (e.key === 'Tab' && !this.readOnly) {
        e.preventDefault();
        const start = this.selectionStart;
        const end = this.selectionEnd;
        this.value = this.value.substring(0, start) + '  ' + this.value.substring(end);
        this.selectionStart = this.selectionEnd = start + 2;
    }
}

/**
 * Debounce helper function
 */
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

/**
 * Load OpAMP status and connected agents
 */
export async function loadOpampStatus() {
    const statusContainer = document.getElementById('opamp-status-container');
    const agentsContainer = document.getElementById('agents-container');

    if (!statusContainer) return;

    try {
        const response = await fetch('/api/opamp/status');

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        // Render status in compact single-line format
        statusContainer.innerHTML = `
            <div class="status-item">
                <span class="status-label">Status</span>
                <span class="status-value connected">${escapeHtml(data.status || 'OK')}</span>
            </div>
            <div class="status-item">
                <span class="status-label">Agents</span>
                <span class="status-value">${escapeHtml(data.agent_count || 0)}</span>
            </div>
        `;

        // Render agents in compact single-line format
        if (data.agents && Object.keys(data.agents).length > 0) {
            agentsContainer.innerHTML = Object.entries(data.agents).map(([id, agent]) => `
                <div class="agent-card">
                    <span class="agent-status ${escapeHtml(agent.status)}">${escapeHtml(agent.status)}</span>
                    <span class="agent-id">${escapeHtml(id.substring(0, 20))}${id.length > 20 ? '...' : ''}</span>
                    <span class="agent-info">
                        <span class="agent-info-label">Type:</span>
                        <span class="agent-info-value">${escapeHtml(agent.agent_type || 'OTel Collector')}</span>
                    </span>
                </div>
            `).join('');
        } else {
            agentsContainer.innerHTML = '<div class="empty-state" style="font-size: 10px; padding: 4px;">No collectors connected</div>';
        }

    } catch (error) {
        console.error('Error loading OpAMP status:', error);
        statusContainer.innerHTML = `
            <div class="status-item">
                <span class="status-label">Status</span>
                <span class="status-value disconnected">Unavailable</span>
            </div>
        `;
        agentsContainer.innerHTML = '<div class="empty-state" style="font-size: 10px; padding: 4px;">Unable to connect</div>';
    }
}

/**
 * Format timestamp for display
 */
function formatTimestamp(timestamp) {
    if (!timestamp) return 'N/A';
    try {
        const date = new Date(timestamp);
        return date.toLocaleString();
    } catch {
        return timestamp;
    }
}

/**
 * Refresh OpAMP status (called by button click)
 */
export async function refreshOpampStatus() {
    await loadOpampStatus();
}

/**
 * Load current collector config from OpAMP server
 */
export async function loadCollectorConfig() {
    const editor = document.getElementById('collector-config-editor');
    const statusEl = document.getElementById('config-status');

    if (!editor) return;

    setConfigStatus('pending', 'Loading...');

    try {
        const response = await fetch('/api/opamp/config');

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        if (data.config) {
            editor.value = data.config;
            editor.readOnly = false;
            updateLineNumbers();
            currentConfig = data.config;
            effectiveConfig = data.effective_config || '';
            writtenDraft = null;
            const toggle = document.getElementById('collector-show-defaults');
            if (toggle) toggle.checked = false;
            const note = document.getElementById('collector-config-source');
            if (note) note.textContent = SOURCE_NOTES[data.source] || '';
            setConfigStatus('success', 'Loaded');
            setTimeout(() => setConfigStatus(''), 2000);
        } else if (data.status === 'no_agents_connected') {
            // No agents connected - load default config
            setConfigStatus('pending', 'No agents connected - loading default');
            await loadTemplate('default');
            setConfigStatus('success', 'Loaded default config');
            setTimeout(() => setConfigStatus(''), 2000);
        } else {
            // Fallback to default if no config available
            setConfigStatus('pending', 'Loading default config');
            await loadTemplate('default');
            setConfigStatus('success', 'Loaded default config');
            setTimeout(() => setConfigStatus(''), 2000);
        }

        await validateConfig();

    } catch (error) {
        console.error('Error loading config:', error);
        // On error, fallback to default config
        setConfigStatus('pending', 'Loading default config');
        try {
            await loadTemplate('default');
            setConfigStatus('success', 'Loaded default config');
            setTimeout(() => setConfigStatus(''), 2000);
        } catch (templateError) {
            setConfigStatus('error', 'Failed to load');
        }
    }
}

/**
 * Swap the editor between the written config and the collector's report with every default (read-only).
 */
export function toggleConfigDefaults(show) {
    const editor = document.getElementById('collector-config-editor');
    if (!editor) return;
    if (show && !effectiveConfig) {         // nothing reported: leave the box unchecked
        const toggle = document.getElementById('collector-show-defaults');
        if (toggle) toggle.checked = false;
        return;
    }
    if (show) {
        writtenDraft = editor.value;
        editor.value = effectiveConfig;
    } else if (writtenDraft !== null) {
        editor.value = writtenDraft;
        writtenDraft = null;
    }
    editor.readOnly = show;
    updateLineNumbers();
}

/**
 * Reset config editor to default
 */
export async function resetConfigToDefault() {
    // Load the 'default' template
    await loadTemplate('default');
    setConfigStatus('success', 'Reset to default');
    setTimeout(() => setConfigStatus(''), 2000);
}

// Store pending config for diff confirmation
let pendingConfig = null;

/**
 * Compute diff between two config strings
 */
function computeDiff(oldConfig, newConfig) {
    // Ensure we have valid strings
    const safeOldConfig = oldConfig || '';
    const safeNewConfig = newConfig || '';
    const oldLines = safeOldConfig.split('\n');
    const newLines = safeNewConfig.split('\n');

    // Simple line-by-line diff algorithm
    const diff = [];
    let oldIndex = 0;
    let newIndex = 0;

    while (oldIndex < oldLines.length || newIndex < newLines.length) {
        if (oldIndex >= oldLines.length) {
            // Only new lines left
            diff.push({ type: 'added', line: newLines[newIndex] });
            newIndex++;
        } else if (newIndex >= newLines.length) {
            // Only old lines left
            diff.push({ type: 'removed', line: oldLines[oldIndex] });
            oldIndex++;
        } else if (oldLines[oldIndex] === newLines[newIndex]) {
            // Lines match
            diff.push({ type: 'context', line: oldLines[oldIndex] });
            oldIndex++;
            newIndex++;
        } else {
            // Lines differ - check if it's an addition or deletion
            // Look ahead to find matching line
            let foundMatch = false;
            for (let lookAhead = 1; lookAhead <= 5 && newIndex + lookAhead < newLines.length; lookAhead++) {
                if (oldLines[oldIndex] === newLines[newIndex + lookAhead]) {
                    // Found match ahead - these are additions
                    for (let i = 0; i < lookAhead; i++) {
                        diff.push({ type: 'added', line: newLines[newIndex + i] });
                    }
                    newIndex += lookAhead;
                    foundMatch = true;
                    break;
                }
            }

            if (!foundMatch) {
                // Check if old line appears later in new config
                let foundOld = false;
                for (let lookAhead = 1; lookAhead <= 5 && oldIndex + lookAhead < oldLines.length; lookAhead++) {
                    if (newLines[newIndex] === oldLines[oldIndex + lookAhead]) {
                        // Found match ahead - these are deletions
                        for (let i = 0; i < lookAhead; i++) {
                            diff.push({ type: 'removed', line: oldLines[oldIndex + i] });
                        }
                        oldIndex += lookAhead;
                        foundOld = true;
                        break;
                    }
                }

                if (!foundOld) {
                    // Lines are different - mark as removed and added
                    diff.push({ type: 'removed', line: oldLines[oldIndex] });
                    diff.push({ type: 'added', line: newLines[newIndex] });
                    oldIndex++;
                    newIndex++;
                }
            }
        }
    }

    return diff;
}

/**
 * Render diff in the modal
 */
function renderDiff(diff) {
    const diffContent = document.getElementById('config-diff-content');
    if (!diffContent) return;

    // Handle null/undefined diff
    if (!diff || !Array.isArray(diff)) {
        diffContent.innerHTML = '<div class="diff-no-changes">No changes detected</div>';
        return;
    }

    if (diff.length === 0 || diff.every(d => d.type === 'context')) {
        diffContent.innerHTML = '<div class="diff-no-changes">No changes detected</div>';
        return;
    }

    let html = '';
    let hasChanges = false;

    for (const item of diff) {
        if (item.type === 'context') {
            html += `<div class="diff-line context">${escapeHtml(item.line)}</div>`;
        } else {
            hasChanges = true;
            html += `<div class="diff-line ${item.type}">${escapeHtml(item.line)}</div>`;
        }
    }

    if (!hasChanges) {
        diffContent.innerHTML = '<div class="diff-no-changes">No changes detected</div>';
    } else {
        diffContent.innerHTML = html;
    }
}


/**
 * Format validation errors for display
 */
function formatValidationErrors(errors) {
    if (!errors || errors.length === 0) {
        return 'Configuration has errors';
    }

    let html = '<div class="validation-errors">';

    for (const error of errors) {
        html += '<div class="validation-error-item">';
        html += `<span class="error-section">${escapeHtml(error.section)}</span>: `;
        html += `<span class="error-message">${escapeHtml(error.message)}</span>`;

        if (error.valid_values && error.valid_values.length > 0) {
            // Format valid values in a more readable way
            const maxDisplay = 8;
            const displayValues = error.valid_values.slice(0, maxDisplay);
            const remaining = error.total_valid - maxDisplay;

            html += '<div class="error-hint">Valid options: ';
            // Display as comma-separated list with better spacing
            html += `<code>${displayValues.map(v => escapeHtml(v)).join(', ')}</code>`;
            if (remaining > 0) {
                html += ` <span class="hint-more">and ${remaining} more...</span>`;
            }
            html += '</div>';
        }

        html += '</div>';
    }

    html += '</div>';
    return html;
}

/**
 * Show config diff modal
 */
export async function showConfigDiff() {
    leaveDefaultsView();
    const editor = document.getElementById('collector-config-editor');
    if (!editor) return;

    const newConfig = editor.value;

    // Validate first
    const isValid = await validateConfig();
    if (!isValid) {
        setConfigStatus('error', 'Invalid YAML');
        return;
    }

    // Always fetch the latest running config from the collector for accurate diff
    try {
        const response = await fetch('/api/opamp/config');
        if (response.ok) {
            const data = await response.json();
            if (data.config) {
                currentConfig = data.config;
                runningConfigLoaded = true;
            }
        }
    } catch (error) {
        console.error('Error loading current config:', error);
    }

    // If still no current config, use empty string
    const oldConfig = currentConfig || '';

    // Compute and render diff
    const diff = computeDiff(oldConfig, newConfig);
    renderDiff(diff);

    // Store pending config
    pendingConfig = newConfig;

    // Show modal
    const modal = document.getElementById('config-diff-modal');
    if (modal) {
        modal.style.display = 'flex';
    }
}

/**
 * Close config diff modal
 */
export function closeConfigDiff() {
    const modal = document.getElementById('config-diff-modal');
    if (modal) {
        modal.style.display = 'none';
    }
    pendingConfig = null;
}

/**
 * Confirm and apply config after showing diff
 */
export async function confirmApplyConfig() {
    if (!pendingConfig) {
        closeConfigDiff();
        return;
    }

    // Save config before closing modal (closeConfigDiff sets pendingConfig to null)
    const configToApply = pendingConfig;

    closeConfigDiff();

    // Apply the saved config
    const editor = document.getElementById('collector-config-editor');
    if (editor) {
        editor.value = configToApply;
        updateLineNumbers();
    }

    // Now apply it
    await applyCollectorConfigDirect(configToApply);
}

/**
 * Apply the current config via OpAMP (internal function)
 */
async function applyCollectorConfigDirect(config) {
    setConfigStatus('pending', 'Applying...');

    // Validate config parameter
    if (!config || typeof config !== 'string') {
        setConfigStatus('error', 'Failed: No configuration to apply');
        return;
    }

    try {
        const payload = { config };
        console.log('Sending config update request, config length:', config.length);

        const response = await fetch('/api/opamp/config', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(payload)
        });

        // Clone response for error handling (response can only be read once)
        const responseClone = response.clone();

        if (!response.ok) {
            // Try to parse as JSON first, fallback to text
            let errorMessage = `HTTP ${response.status}: ${response.statusText}`;
            try {
                const contentType = response.headers.get('content-type');
                if (contentType && contentType.includes('application/json')) {
                    const errorData = await response.json();

                    // Handle FastAPI validation errors (422) - detail is an array
                    if (response.status === 422 && Array.isArray(errorData.detail)) {
                        const validationErrors = errorData.detail.map(err => {
                            const loc = err.loc ? err.loc.join('.') : '';
                            const msg = err.msg || 'Validation error';
                            return loc ? `${loc}: ${msg}` : msg;
                        }).join('; ');
                        errorMessage = `Validation error: ${validationErrors}`;
                    } else {
                        // Handle other error formats
                        errorMessage = errorData.detail || errorData.message || errorData.error || JSON.stringify(errorData);
                    }
                } else {
                    const errorText = await response.text();
                    if (errorText) {
                        errorMessage = errorText;
                    }
                }
            } catch (e) {
                // If parsing fails, try to get text from clone
                try {
                    const errorText = await responseClone.text();
                    if (errorText && errorText.trim()) {
                        errorMessage = errorText.trim();
                    }
                } catch (e2) {
                    console.error('Failed to extract error message:', e2);
                }
            }
            throw new Error(errorMessage);
        }

        let data;
        try {
            data = await response.json();
        } catch (jsonError) {
            console.error('Failed to parse response JSON:', jsonError);
            throw new Error(`Invalid response from server: ${jsonError.message || 'Could not parse JSON'}`);
        }

        if (!data) {
            throw new Error('Empty response from server');
        }

        const affectedCount = (data.affected_instance_ids && Array.isArray(data.affected_instance_ids))
            ? data.affected_instance_ids.length
            : 0;
        setConfigStatus('success', `Applied to ${affectedCount} agent(s)`);
        currentConfig = config;

        // Refresh status after a short delay
        setTimeout(() => {
            loadOpampStatus();
            setConfigStatus('');
        }, 3000);

    } catch (error) {
        console.error('Error applying config:', error);
        console.error('Error type:', typeof error);
        console.error('Error constructor:', error?.constructor?.name);
        console.error('Error keys:', error ? Object.keys(error) : 'N/A');

        // Extract error message properly - handle various error object types
        let errorMessage = 'Unknown error';
        if (error instanceof Error) {
            errorMessage = error.message || error.toString();
        } else if (typeof error === 'string') {
            errorMessage = error;
        } else if (error && typeof error === 'object') {
            // Try various common error message fields
            errorMessage = error.detail || error.message || error.error || error.msg || error.toString();
            // If still not found, stringify the object but limit length
            if (!errorMessage || errorMessage === '[object Object]') {
                try {
                    const stringified = JSON.stringify(error);
                    errorMessage = stringified.length > 200 ? stringified.substring(0, 200) + '...' : stringified;
                } catch (e) {
                    errorMessage = String(error);
                }
            }
        } else {
            errorMessage = String(error);
        }

        setConfigStatus('error', `Failed: ${errorMessage}`);
    }
}

/**
 * Apply the current config via OpAMP (public function - shows diff first)
 */
export async function applyCollectorConfig() {
    leaveDefaultsView();
    const editor = document.getElementById('collector-config-editor');
    if (!editor) return;

    const config = editor.value;

    // Validate first
    const isValid = await validateConfig();
    if (!isValid) {
        setConfigStatus('error', 'Invalid YAML');
        return;
    }

    // Show diff first, then user can confirm
    await showConfigDiff();
}

/**
 * Set config status indicator
 */
function setConfigStatus(type, message) {
    const statusEl = document.getElementById('config-status');
    if (!statusEl) return;

    statusEl.className = 'config-status';
    if (type) {
        statusEl.className = `config-status ${type}`;
        statusEl.textContent = message;
    }
}

/**
 * Validate YAML config (enhanced validation with YAML parsing)
 */
export async function validateConfig() {
    const editor = document.getElementById('collector-config-editor');
    const validationEl = document.getElementById('config-validation');

    if (!editor || !validationEl) return false;

    const config = editor.value;

    // Basic structure checks first
    try {
        const lines = config.split('\n');
        let hasService = false;
        let hasReceivers = false;
        let hasExporters = false;

        for (let i = 0; i < lines.length; i++) {
            const line = lines[i];
            const trimmed = line.trim();

            // Skip empty lines and comments
            if (!trimmed || trimmed.startsWith('#')) continue;

            // Check for required sections
            if (trimmed.startsWith('service:')) hasService = true;
            if (trimmed.startsWith('receivers:')) hasReceivers = true;
            if (trimmed.startsWith('exporters:')) hasExporters = true;

            // Check for invalid characters in keys
            if (trimmed.includes('\t')) {
                validationEl.className = 'config-validation invalid';
                validationEl.textContent = `Line ${i + 1}: Tab characters not allowed in YAML, use spaces`;
                return false;
            }
        }

        // Check for required sections
        const missing = [];
        if (!hasReceivers) missing.push('receivers');
        if (!hasExporters) missing.push('exporters');
        if (!hasService) missing.push('service');

        if (missing.length > 0) {
            validationEl.className = 'config-validation invalid';
            validationEl.textContent = `Missing required sections: ${missing.join(', ')}`;
            return false;
        }

        // Try to parse YAML - this will catch syntax errors
        try {
            // Use server-side validation for more thorough checking
            const response = await fetch('/api/opamp/validate', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ config })
            });

            if (response.ok) {
                const result = await response.json();
                if (result.valid) {
                    validationEl.className = 'config-validation valid';
                    validationEl.textContent = 'Configuration is valid';
                    return true;
                } else {
                    validationEl.className = 'config-validation invalid';
                    // Format errors nicely if structured errors are provided
                    if (result.errors && Array.isArray(result.errors) && result.errors.length > 0) {
                        validationEl.innerHTML = formatValidationErrors(result.errors);
                    } else {
                        validationEl.textContent = result.error || 'Configuration has errors';
                    }
                    return false;
                }
            } else {
                // Fallback to basic validation if server validation fails
                const error = await response.json().catch(() => ({ detail: 'Validation failed' }));
                validationEl.className = 'config-validation invalid';
                validationEl.textContent = error.detail || 'Validation error';
                return false;
            }
        } catch (fetchError) {
            // If server validation is unavailable, do basic YAML parsing check
            // Try to use js-yaml if available, otherwise just mark as "needs server validation"
            if (typeof window.jsyaml !== 'undefined') {
                try {
                    window.jsyaml.load(config);
                    validationEl.className = 'config-validation valid';
                    validationEl.textContent = 'Configuration syntax is valid (full validation requires server)';
                    return true;
                } catch (yamlError) {
                    validationEl.className = 'config-validation invalid';
                    validationEl.textContent = `YAML syntax error: ${yamlError.message}`;
                    return false;
                }
            } else {
                // No YAML parser available - just check structure
                validationEl.className = 'config-validation warning';
                validationEl.textContent = 'Basic structure OK (full validation requires server)';
                return true; // Allow it through, server will catch errors
            }
        }

    } catch (error) {
        validationEl.className = 'config-validation invalid';
        validationEl.textContent = `Validation error: ${error.message}`;
        return false;
    }
}

/**
 * Load a config template from API
 * Note: This loads a template into the EDITOR only - it does NOT update currentConfig
 * currentConfig always represents the actual running config from the collector
 */
export async function loadTemplate(templateId) {
    leaveDefaultsView();
    const editor = document.getElementById('collector-config-editor');
    if (!editor) return;

    setConfigStatus('pending', 'Loading template...');

    try {
        const response = await fetch(`/api/opamp/templates/${templateId}`);
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();
        if (data.config) {
            editor.value = data.config;
            updateLineNumbers();
            // Do NOT update currentConfig here - it should only reflect the running config
            await validateConfig();
            setConfigStatus('success', `Loaded "${templateId}" template`);
            setTimeout(() => setConfigStatus(''), 2000);
        } else {
            setConfigStatus('error', 'Template has no config');
        }
    } catch (error) {
        console.error('Error loading template:', error);
        setConfigStatus('error', `Failed to load template: ${error.message}`);
    }
}

// Export functions to window for HTML onclick handlers
window.refreshOpampStatus = refreshOpampStatus;
window.loadCollectorConfig = loadCollectorConfig;
window.resetConfigToDefault = resetConfigToDefault;
window.applyCollectorConfig = applyCollectorConfig;
window.showConfigDiff = showConfigDiff;
window.closeConfigDiff = closeConfigDiff;
window.confirmApplyConfig = confirmApplyConfig;
window.closeConfigDiff = closeConfigDiff;
window.confirmApplyConfig = confirmApplyConfig;
window.loadTemplate = loadTemplate;
window.copyCurrentConfig = copyCurrentConfig;
window.toggleConfigDefaults = toggleConfigDefaults;

/**
 * Update line numbers based on editor content
 */
function updateLineNumbers() {
    const editor = document.getElementById('collector-config-editor');
    const lineNumbers = document.getElementById('collector-line-numbers');
    if (!editor || !lineNumbers) return;

    const lines = editor.value.split('\n').length;

    // Create text content like "1\n2\n3..."
    const linesText = Array.from({ length: lines }, (_, i) => i + 1).join('\n');

    // Only update if different to verify DOM unnecessary updates
    if (lineNumbers.textContent !== linesText) {
        lineNumbers.textContent = linesText;
    }
}

/**
 * Sync scroll between editor and line numbers
 */
function syncEditorScroll() {
    const editor = document.getElementById('collector-config-editor');
    const lineNumbers = document.getElementById('collector-line-numbers');
    if (editor && lineNumbers) {
        lineNumbers.scrollTop = editor.scrollTop;
    }
}

/**
 * Copy current config to clipboard
 */
export async function copyCurrentConfig() {
    const editor = document.getElementById('collector-config-editor');
    if (!editor) return;

    try {
        await navigator.clipboard.writeText(editor.value);
        setConfigStatus('success', 'Copied to clipboard!');
        setTimeout(() => setConfigStatus(''), 2000);
    } catch (err) {
        console.error('Failed to copy:', err);
        setConfigStatus('error', 'Failed to copy');
    }
}
