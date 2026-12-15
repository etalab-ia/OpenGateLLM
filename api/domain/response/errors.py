from dataclasses import dataclass


@dataclass
class UnsupportedResponsesParametersError:
    params: list[str]
