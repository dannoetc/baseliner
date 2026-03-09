from fastapi import APIRouter

from . import (
    agent_releases,
    dashboard,
    devices,
    incident_center,
    incidents,
    integrations,
    misc,
    oidc,
    onboarding,
    policies,
    remediation,
    runs,
    script_library,
    software_library,
    tenants,
    updates,
    webhooks,
)

router = APIRouter()
router.include_router(agent_releases.router)
router.include_router(oidc.router)
router.include_router(tenants.router)
router.include_router(dashboard.router)
router.include_router(incident_center.router)
router.include_router(incidents.router)
router.include_router(devices.router)
router.include_router(policies.router)
router.include_router(software_library.router)
router.include_router(script_library.router)
router.include_router(webhooks.router)
router.include_router(runs.router)
router.include_router(misc.router)
router.include_router(integrations.router)
router.include_router(remediation.router)
router.include_router(onboarding.router)
router.include_router(updates.router)

__all__ = ["router"]
