from datetime import datetime


def describe_day_period(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 15:
        return "afternoon"
    if 15 <= hour < 17:
        return "late afternoon; evening is approaching"
    if 17 <= hour < 21:
        return "evening"
    return "night"


def get_current_time() -> str:
    """Get the current time in this computer's configured local timezone."""
    now = datetime.now().astimezone()
    timezone_name = now.tzname() or "local timezone"
    formatted_time = now.strftime("%I:%M %p").lstrip("0")
    day_period = describe_day_period(now.hour)
    return (
        f"Current local time ({timezone_name}, UTC{now.strftime('%z')}): "
        f"{now.strftime('%Y-%m-%d')}, {formatted_time} "
        f"({day_period})"
    )
