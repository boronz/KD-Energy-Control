"""EV-laadpuntregeling met één expliciete state machine en één schrijver.

De module splitst de oude, verspreide EV-logica in vier lagen:

* ``types``     : gedeelde modellen (modi, laderstatus, beslissing, snapshot).
* ``policy``    : pure mode-logica; geen I/O en geen tijdklok.
* ``actuator``  : ramp, dode zone, fasewissel-state-machine en timeouts.
* ``controller``: verbindt policy en actuator met de hardware-interface.

De engine levert alleen de context (huis, plan-slot, veiligheid, taak-
overrides) en voert de commando's uit via ``EvHardware``.
"""

from .actuator import EvActuator
from .controller import EvController
from .policy import EvPolicy
from .types import (
    EV_MODES,
    ChargerState,
    EvDecision,
    EvHardware,
    EvMode,
    EvReason,
    EvSnapshot,
    normalize_charge_state,
)

__all__ = [
    "EV_MODES",
    "ChargerState",
    "EvActuator",
    "EvController",
    "EvDecision",
    "EvHardware",
    "EvMode",
    "EvPolicy",
    "EvReason",
    "EvSnapshot",
    "normalize_charge_state",
]
