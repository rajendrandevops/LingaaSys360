"""Read-only service registration inspection; not activated by preview IPC."""


def inspect_service_registration(expected_binary):
    import win32service

    manager = handle = None
    try:
        manager = win32service.OpenSCManager(
            None, None, win32service.SC_MANAGER_CONNECT
        )
        handle = win32service.OpenService(
            manager,
            "LingaaSys360Agent",
            win32service.SERVICE_QUERY_CONFIG | win32service.SERVICE_QUERY_STATUS,
        )
        config = win32service.QueryServiceConfig(handle)
        status = win32service.QueryServiceStatus(handle)
        actual_path = config[3].strip().strip('"').casefold()
        return {
            "registered": True,
            "account_is_localservice": config[7].casefold()
            == r"nt authority\localservice",
            "automatic_start": config[1] == win32service.SERVICE_AUTO_START,
            "binary_matches": actual_path == str(expected_binary).casefold(),
            "running": status[1] == win32service.SERVICE_RUNNING,
            "localservice_credential_readability": "not_attested",
            "authenticated_service_heartbeat": "not_attested",
            "inventory_assignment": "not_attested",
            "installation_succeeded": False,
        }
    except Exception:  # noqa: BLE001 -- do not expose native paths/account/error details.
        raise RuntimeError("SETUP_SERVICE_VERIFICATION_UNAVAILABLE") from None
    finally:
        if handle is not None:
            win32service.CloseServiceHandle(handle)
        if manager is not None:
            win32service.CloseServiceHandle(manager)
