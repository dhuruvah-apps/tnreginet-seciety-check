"""Keep only Pydantic v2 modules needed by the application."""

hiddenimports = [
    "pydantic.main",
    "pydantic.fields",
    "pydantic.types",
    "pydantic.config",
    "pydantic.functional_validators",
    "pydantic.functional_serializers",
    "pydantic.json_schema",
    "pydantic.networks",
]
