"""Contract: the authentication database (accounts, attributes, access rules).

Implemented by D1 in src/top/libs/authdb.py. Used by the simulator at every
login (read at run time, never baked into hostapd/RADIUS files) and by the
editor's account editor (D2). Pure Python, no Tk, no Mininet.

Storage: JSON file, default src/top/data/auth/auth.json (local, not in Git):

{
  "version": 1,
  "accounts": [
    {"identity": "alice@example.test", "password": "...",          # demo; may be a hash
     "attributes": {"level": 3, "department": "sales", "admin": false}}
  ],
  "rules": [                                   # first matching rule decides
    {"name": "managers", "when": [["level", ">=", 3]], "ssids": ["Corp-Staff"],
     "vlan": "staff", "allow": true},
    {"name": "guests", "when": [], "ssids": ["Corp-Guest"], "vlan": "guest", "allow": true}
  ],
  "default": {"allow": false}
}

Conditions: [attribute, op, value] with op in
  ==  !=  >  >=  <  <=  in  not_in  contains  matches (regex)
All conditions of a rule must hold (AND). A rule may also have "any": [...]
(OR group). Missing attribute => the condition is false.
"""
from typing import Any, Dict, List, Optional, Protocol, Sequence, TypedDict

OPERATORS = ('==', '!=', '>', '>=', '<', '<=', 'in', 'not_in', 'contains',
             'matches')
DEFAULT_PATH = 'auth/auth.json'          # relative to src/top/data/


class Decision(TypedDict):
    allow: bool
    vlan: Optional[str]              # VLAN name to place the station in
    rule: Optional[str]              # name of the rule that decided
    reason: str


class AuthDB(Protocol):
    path: str

    def load(self) -> None: ...

    def save(self) -> None: ...

    def accounts(self) -> List[Dict[str, Any]]: ...

    def add_account(self, identity: str, password: str,
                    attributes: Optional[Dict[str, Any]] = None) -> None: ...

    def update_account(self, identity: str, **changes: Any) -> None: ...

    def remove_account(self, identity: str) -> None: ...

    def rules(self) -> List[Dict[str, Any]]: ...

    def set_rules(self, rules: Sequence[Dict[str, Any]]) -> None: ...

    def check_password(self, identity: str, password: str) -> bool: ...

    def decide(self, identity: str, ssid: str,
               password: Optional[str] = None) -> Decision:
        """Evaluate the rules for this identity on this SSID (password
        checked when given). Re-reads the file if it changed on disk."""


def open_db(path: Optional[str] = None) -> AuthDB:
    """Open (or create empty) the database; path relative to src/top/data/
    unless absolute."""
    raise NotImplementedError
