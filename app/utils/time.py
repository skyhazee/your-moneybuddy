from datetime import timezone
import pytz

WIB = pytz.timezone("Asia/Jakarta")


def format_wib(dt):
    """
    Convert UTC datetime from DB to WIB string
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_wib = dt.astimezone(WIB)
    return dt_wib.strftime("%d %b %Y %H:%M WIB")

