"""Application configuration and settings"""

import os


class Settings:
    """Application settings loaded from environment variables"""
    
    # Server
    port: int = int(os.getenv("PORT", "5002"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    
    # OpAMP
    opamp_server_url: str = os.getenv("OPAMP_SERVER_URL", "http://localhost:4321")
    otelcol_default_config: str = os.getenv("OTELCOL_DEFAULT_CONFIG", "/app/otelcol-config.yaml")
    otelcol_templates_dir: str = os.getenv("OTELCOL_TEMPLATES_DIR", "/app/otelcol-templates")
    
    # OTLP
    otel_service_name: str = os.getenv("OTEL_SERVICE_NAME", "tinyolly-ui")
    otel_exporter_otlp_metrics_endpoint: str = os.getenv(
        "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
        "http://localhost:4318/v1/metrics"
    )
    otel_exporter_otlp_logs_endpoint: str = os.getenv(
        "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
        "http://localhost:4318/v1/logs"
    )
    
    # Deployment
    deployment_env: str = os.getenv("DEPLOYMENT_ENV", "docker")


settings = Settings()
