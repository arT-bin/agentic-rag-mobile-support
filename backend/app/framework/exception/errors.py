class AppException(Exception):
    code = "APP_ERROR"
    status_code = 500

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        if code:
            self.code = code
        self.message = message


class BusinessException(AppException):
    code = "BUSINESS_ERROR"
    status_code = 400


class InfrastructureException(AppException):
    code = "INFRASTRUCTURE_ERROR"
    status_code = 503


class ModelException(AppException):
    code = "MODEL_ERROR"
    status_code = 502
