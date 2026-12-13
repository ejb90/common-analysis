"""Public errors retain compatibility with existing built-in exception handlers."""


class AnalysisError(Exception):
    """Base class for common-analysis domain errors."""


class ValidationError(AnalysisError, ValueError):
    """Invalid coordinates, values or arguments."""


class SchemaTypeError(AnalysisError, TypeError):
    """A field or column has the wrong type."""


class UnitConversionError(ValidationError):
    """Units are invalid, incompatible or require explicit conversion."""


class StorageError(AnalysisError, ValueError):
    """A saved run is invalid or inconsistent."""


class NumericalError(AnalysisError, ArithmeticError):
    """A calculation cannot safely produce the requested numeric result."""
