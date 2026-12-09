
import re

def parse_command(transcript, *, allow_repeated=False, standalone=False):
    text = transcript.casefold().replace("’", "'").strip()

    
    if re.search(r"\b(don't|do not|never|not)\b", text):
        return None

    toggle_device = r"(?:light|lamp|fan)"
    door_device = r"(?:(?:front\s+)?door|curtain)"
    filler = r"(?:\w+\s+)*?"
    if standalone:
        # Uploaded audio must contain a single directive, not a partial match
        # in a conversation or the first clause of a compound command.
        text = re.sub(r"^please,?\s+", "", text.rstrip(".!?,").strip())
        text = re.sub(r",?\s+please$", "", text)
        door_device = r"(?:front\s+)?door"
        filler = r"(?:the\s+)?"

    patterns = (
        rf"\b(?:turn|switch)\s+(?P<action>on|off)\s+{filler}(?P<device>{toggle_device})\b(?!\s+(?:on|off)\b)",
        rf"\b(?:turn|switch)\s+{filler}(?P<device>{toggle_device})\s+(?P<action>on|off)\b",
        rf"\b(?P<action>open|close)\s+{filler}(?P<device>{door_device})\b",
        rf"\b(?P<device>{door_device})\s+{filler}(?P<action>open|close)\b",
    )
    if standalone:
        matches = [match for pattern in patterns if (match := re.fullmatch(pattern, text))]
    else:
        matches = [match for pattern in patterns for match in re.finditer(pattern, text)]
    if not matches:
        return None

    first = matches[0]
    if len(matches) > 1:
        phrase = " ".join(first.group().split())
        normalized = " ".join(re.sub(r"[.!?,]+", " ", text).split())
        if not allow_repeated or normalized != " ".join([phrase] * len(matches)):
            return None

    device = first["device"]
    if device == "lamp":
        device = "light"
    elif device.endswith("door"):
        device = "door"
    return {"device": device.upper(), "action": first["action"].upper()}


if __name__ == "__main__":
    tests = [
        "Turn on the light",
        "Turn off the fan",
        "Open the curtain",
        "Close the door",
        "Hello everyone",
        "Don't turn on the fan"
    ]

    for text in tests:
        print(text, "=>", parse_command(text))
