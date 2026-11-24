
import re

def parse_command(transcript):
    text = transcript.lower().strip()

    
    if re.search(r"\b(don't|do not|never|not)\b", text):
        return None

    #light and fan
    pattern1 = r"\bturn\s+(on|off)\s+(?:the\s+)?(light|lamp|fan)\b"

    #door and curtain
    pattern2 = r"\b(open|close)\s+(?:the\s+)?(door|curtain)\b"

    matches = []

    for match in re.finditer(pattern1, text):
        action, device = match.groups()
        if device == "lamp":
            device = "light"
        matches.append({
            "device": device.upper(),
            "action": action.upper()
        })

    for match in re.finditer(pattern2, text):
        action, device = match.groups()
        matches.append({
            "device": device.upper(),
            "action": action.upper()
        })

    #accept one command only
    if len(matches) != 1:
        return None

    return matches[0]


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
