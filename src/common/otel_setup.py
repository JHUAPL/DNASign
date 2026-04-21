# otel_setup.py
import logging
from pathlib import Path
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export import ConsoleSpanExporter

# Log file configuration
LOG_FILE = Path(__file__).parent.parent.parent / "logs" / "genomic_sign_verify.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, mode="a"),
        logging.StreamHandler(),  # also print to stdout
    ],
)
logger = logging.getLogger("genomic-signature")

# OpenTelemetry tracer setup
trace.set_tracer_provider(TracerProvider())
# Here we use ConsoleSpanExporter to produce JSON-ish output that will go to stdout
trace.get_tracer_provider().add_span_processor(
    SimpleSpanProcessor(ConsoleSpanExporter())
)

tracer = trace.get_tracer(__name__)
