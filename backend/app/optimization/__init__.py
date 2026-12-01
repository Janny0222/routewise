"""Route optimization core: pure functions over integers, no database or HTTP.

preflight → OR-Tools CVRP (solver) → independent check (validator); plus the
pick-order baseline and the cost estimate. Architecture doc §D is the contract.
"""
