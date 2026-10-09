# LingaaSys360 Agent Windows validation checklist

Run these steps only on an approved Windows test machine against a local or test LingaaSys360 backend over HTTPS for non-local network use.

1. Build/package the agent on Windows.
2. Confirm binaries install under `%ProgramFiles%\LingaaSys360\Agent\`.
3. Confirm mutable state/logs use `%ProgramData%\LingaaSys360\Agent\state\` and `%ProgramData%\LingaaSys360\Agent\logs\`.
4. Generate an enrollment token from the portal.
5. Enroll the agent using the elevated console command.
6. Verify the enrollment token is not stored on disk.
7. Verify the device credential is DPAPI-protected and not plaintext.
8. Install the `LingaaSys360Agent` Windows Service.
9. Start the service.
10. Verify the device appears Online.
11. Verify the device begins Unassigned.
12. Assign the device to an employee through the portal.
13. Verify Employee Detail shows the assigned device.
14. Stop the backend temporarily.
15. Verify the service remains alive and retries.
16. Restore the backend.
17. Verify heartbeat reconnects.
18. Restart Windows.
19. Verify the service auto-starts.
20. Verify the same Device UID is retained.
21. Verify no duplicate Device record is created.
22. Stop the service.
23. Start the service.
24. Test normal administrator service removal/uninstall.

Do not run this checklist against production during Batch 3 validation.
