"""Synthetic Technohealth-like data generator (see docs/architecture/sandbox.md)."""

from sandbox.generator.core import (
    CATALOGUE,
    GENERATOR_VERSION,
    GenerationError,
    PatientConfig,
    generate_cohort,
    generate_patient,
    load_cohort,
)

__all__ = [
    "CATALOGUE",
    "GENERATOR_VERSION",
    "GenerationError",
    "PatientConfig",
    "generate_cohort",
    "generate_patient",
    "load_cohort",
]
