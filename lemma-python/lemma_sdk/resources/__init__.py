"""Pod/org resource classes, imported lazily.

Each resource module imports its own slice of the generated API + models. The
client only touches a couple of resources per command, so importing them all
eagerly here would load the whole generated tree on every SDK use. PEP 562
__getattr__ loads each resource module only when its class is first referenced.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

_NAME_TO_MODULE = {
    "AgentHosts": "agent_hosts",
    "WebLogins": "web_logins",
    "Machines": "machines",
    "PodAgents": "agents",
    "PodCalls": "calls",
    "PodConversations": "conversations",
    "PodDecisions": "decisions",
    "PodQueries": "data",
    "PodRecords": "data",
    "PodTables": "data",
    "Table": "data",
    "PodApps": "apps",
    "PodBundleInstalls": "bundle_installs",
    "PodFiles": "files",
    "PodFunctions": "functions",
    "ChannelSources": "sources",
    "PodChannels": "channels",
    "PodContacts": "contacts",
    "PodWebWidgets": "web_widgets",
    "PodHooks": "hooks",
    "BoundConnectors": "connectors",
    "PodMembers": "members",
    "PodJoinRequests": "members",
    "PodRoles": "members",
    "PodLinks": "pod_links",
    "BoundOrg": "orgs",
    "Orgs": "orgs",
    "BoundOrgRuntime": "runtime",
    "BoundPods": "pods",
    "PodSchedules": "schedules",
    "PodSurfaces": "surfaces",
    "UserSurfaces": "surfaces",
    "Tools": "tools",
    "User": "users",
    "PodWorkflows": "workflows",
}

if TYPE_CHECKING:
    from .agent_hosts import AgentHosts
    from .web_logins import WebLogins
    from .machines import Machines
    from .agents import PodAgents
    from .calls import PodCalls
    from .conversations import PodConversations
    from .decisions import PodDecisions
    from .data import PodQueries, PodRecords, PodTables, Table
    from .apps import PodApps
    from .bundle_installs import PodBundleInstalls
    from .files import PodFiles
    from .functions import PodFunctions
    from .sources import ChannelSources
    from .channels import PodChannels
    from .contacts import PodContacts
    from .web_widgets import PodWebWidgets
    from .hooks import PodHooks
    from .connectors import BoundConnectors
    from .members import PodJoinRequests, PodMembers, PodRoles
    from .pod_links import PodLinks
    from .orgs import BoundOrg, Orgs
    from .pods import BoundPods
    from .runtime import BoundOrgRuntime
    from .schedules import PodSchedules
    from .surfaces import PodSurfaces, UserSurfaces
    from .tools import Tools
    from .users import User
    from .workflows import PodWorkflows


def __getattr__(name: str):
    module = _NAME_TO_MODULE.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(f".{module}", __name__), name)
    globals()[name] = value  # cache for subsequent lookups
    return value


def __dir__() -> list[str]:
    return sorted(_NAME_TO_MODULE)


__all__ = [
    "AgentHosts",
    "WebLogins",
    "Machines",
    "BoundConnectors",
    "PodCalls",
    "BoundOrg",
    "BoundPods",
    "Orgs",
    "BoundOrgRuntime",
    "PodAgents",
    "PodConversations",
    "PodDecisions",
    "PodApps",
    "PodBundleInstalls",
    "PodFiles",
    "PodFunctions",
    "ChannelSources",
    "PodChannels",
    "PodContacts",
    "PodWebWidgets",
    "PodHooks",
    "PodMembers",
    "PodJoinRequests",
    "PodRoles",
    "PodLinks",
    "PodQueries",
    "PodRecords",
    "PodSchedules",
    "PodSurfaces",
    "UserSurfaces",
    "PodTables",
    "PodWorkflows",
    "Table",
    "Tools",
    "User",
]
