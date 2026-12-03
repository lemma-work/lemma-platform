"""Addresses Lemma makes up itself, which no mail may ever be sent to.

The owner of a Lemma Desktop installation signs in without an email address
(`app/modules/identity/services/mac_owner.py`). Every account still needs one --
the identity tables, SuperTokens and every place that names a person key on it
-- so that account is given a stand-in on `MAC_OWNER_EMAIL_DOMAIN` until its
owner gives a real one.

The domain is under ``example.com``, which IANA reserves and which accepts no
mail, rather than under a domain Lemma owns: a mistake that reached the network
must bounce, never land in somebody's inbox. `EmailSender.send_email` refuses
these addresses before it opens a connection, so it does not even get that far.
The reserved top-level names (``.invalid``, ``.local``) would say the same thing
more plainly, but the email validator every account passes through refuses them.
"""

from __future__ import annotations

MAC_OWNER_EMAIL_DOMAIN = "this-mac.example.com"


def is_undeliverable(address: str) -> bool:
    """Whether `address` is one Lemma made up and must never mail."""
    _, at, domain = address.strip().rpartition("@")
    return bool(at) and domain.lower() == MAC_OWNER_EMAIL_DOMAIN
