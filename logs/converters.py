from datetime import datetime


class DateConverter:
    """Lets URLs use <date:date> with the format YYYY-MM-DD."""

    regex = r"\d{4}-\d{2}-\d{2}"

    def to_python(self, value):
        # Raises ValueError for impossible dates (e.g. 2026-02-31) -> 404
        return datetime.strptime(value, "%Y-%m-%d").date()

    def to_url(self, value):
        return value.strftime("%Y-%m-%d")
