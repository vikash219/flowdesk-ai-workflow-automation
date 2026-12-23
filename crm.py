"""HubSpot test-workspace adapter. No email sends and no updates to existing contacts."""
import os
import urllib.parse
import httpx

BASE = "https://api.hubapi.com/crm/v3/objects/contacts"

def configured():
    return bool(os.getenv("HUBSPOT_ACCESS_TOKEN") and os.getenv("HUBSPOT_TEST_MODE") == "true")

def sync_contact(lead, client=None):
    if not configured():
        raise RuntimeError("HubSpot sandbox not configured")
    # Restrict this portfolio deployment to synthetic records.
    if lead["email"].rsplit("@", 1)[-1] not in {"example.com", "example.org", "example.net"}:
        raise ValueError("Only synthetic example-domain contacts may be synced")
    headers = {"Authorization": "Bearer " + os.environ["HUBSPOT_ACCESS_TOKEN"]}
    email = lead["email"]
    lookup = BASE + "/" + urllib.parse.quote(email, safe="") + "?idProperty=email&properties=email"
    with httpx.Client(timeout=8, follow_redirects=False, transport=client) as http:
        existing = http.get(lookup, headers=headers)
        if existing.status_code == 200:
            record=existing.json()
            if record.get("properties", {}).get("email", "").lower() != email.lower():
                raise RuntimeError("HubSpot contact verification failed")
            return str(record["id"])
        if existing.status_code != 404:
            existing.raise_for_status()
        names = lead["name"].split(maxsplit=1)
        props = {"email": email, "firstname": names[0], "company": lead["company"]}
        if len(names) == 2:
            props["lastname"] = names[1]
        created = http.post(BASE, headers=headers, json={"properties": props})
        if created.status_code != 409:
            created.raise_for_status()
        # Read back even after a conflict or a successful creation.
        verified = http.get(lookup, headers=headers)
        verified.raise_for_status()
        record = verified.json()
        if record.get("properties", {}).get("email", "").lower() != email.lower():
            raise RuntimeError("HubSpot contact verification failed")
        return str(record["id"])
