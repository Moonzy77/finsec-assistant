"""Display-only formatting for participant names; source data stay untouched."""

def participant_name(name: str) -> str:
    return name.removesuffix(' (синт.)').rstrip() if name.endswith(' (синт.)') else name

def participant_names(names: list[str]) -> list[str]:
    return list(dict.fromkeys(participant_name(name) for name in names))
