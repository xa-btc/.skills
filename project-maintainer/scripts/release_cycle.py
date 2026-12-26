"""Numeric source versions, independent publication sequences and opt-in local changes."""
import re


def numbers(base):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2,3}", base):
        raise ValueError("Select a canonical three- or four-part numeric base")
    return list(map(int, base.split(".")))


def bump(base, kind="patch"):
    parts = numbers(base)
    index = {"patch": len(parts)-1, "minor": 1, "major": 0}[kind]
    parts[index] += 1
    parts[index+1:] = [0] * (len(parts)-index-1)
    return ".".join(map(str, parts))


def identity(base, action, iteration=0):
    numbers(base)
    phase = {"development": "dev", "prerelease": "prerelease", "stable": ""}[action]
    if type(iteration) is not int or (iteration <= 0 if phase else iteration != 0):
        raise ValueError("Invalid publication number")
    return dict(base=base, action=action, iteration=iteration,
                display=base + (f"-{phase}.{iteration:02d}" if phase else ""),
                identifier=base + (f"-{phase}.{iteration}" if phase else ""))


def propose(base, action, records, retry=None):
    """Read (identity, build, verified) tuples. A pending attempt only permits its exact retry."""
    high = 0
    pending = None
    seen = set()
    for item, build, verified in records:
        if identity(item["base"], item["action"], item["iteration"]) != item:
            raise ValueError("Corrupt publication identity")
        if item["action"] == "stable" and numbers(item["base"]) >= numbers(base):
            if not (item["base"] == base and action == "stable" and retry == build and not verified):
                raise ValueError("Stable version issued or pending. Check history and choose a newer base.")
        if (item["base"], item["action"]) != (base, action):
            continue
        number = item["iteration"]
        if number in seen:
            raise ValueError("Duplicate publication number. Reconcile the source history.")
        seen.add(number)
        if not verified:
            if retry != build or pending:
                raise ValueError("Pending Push. Verify the remote before retrying the same Prep.")
            pending = item
        else:
            high = max(high, number)
    result = identity(base, action, 0 if action == "stable" else high+1)
    if pending and pending != result:
        raise ValueError("Pending number conflicts with verified history")
    return result


def choose(base):
    """No mutation or implied consent. The caller rechecks stable and performs the update."""
    options = {k: bump(base, v) for k, v in (("p","patch"), ("m","minor"), ("b","major"))}
    print(f"Local source only. Stable {base} stays published. No build, commit or upload.")
    print(f"P  Patch {options['p']} (default)    M  Minor {options['m']}    B  Major {options['b']}")
    try:
        key = input("Next local version: Enter/P patch, M minor, B major, S skip > ").strip().lower() or "p"
        if key in ("s", "q"):
            return None
        if key not in options:
            print("Unknown choice. Local version unchanged.")
            return None
        target = options[key]
        answer = input(f"Type yes to change local source from {base} to {target}, or press Enter to skip > ").strip().lower()
        return target if answer == "yes" else None
    except (EOFError, KeyboardInterrupt):
        return None
