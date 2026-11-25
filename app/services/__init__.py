"""Service layer: the three domains.

    booking.py     [D1] orchestration - the only place that talks to both domains
    insurance/     [D2] eligibility (see contracts/insurance_v1.py)
    scheduling/    [D3] directory and slots (see contracts/scheduling_v1.py)

Nothing here imports the HTTP layer; nothing in the HTTP layer imports a
concrete domain class directly - it goes through `contracts.implementations`.
"""
