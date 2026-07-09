import re


_md_pattern = re.compile(r"[*#`]")


def strip_markdown(text: str) -> str:
    if not isinstance(text, str):
        return text
    result = _md_pattern.sub("", text)
    result = result.replace("'''", "")
    return result



def strip_markdown_in_dict(d: dict) -> dict:
    """Apply strip_markdown to all string values in a dict."""
    result = {}
    for k, v in d.items():
        if isinstance(v, list):
            result[k] = [strip_markdown(item) if isinstance(item, str) else item for item in v]
        elif isinstance(v, str):
            result[k] = strip_markdown(v)
        else:
            result[k] = v
    return result
