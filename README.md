# mcp-freetrial-upgrade-v2


Design Document: Cloud SQL Managed Upgrade MCP Tool
1. Intent & Scope
Goal: Provide a single, atomic "Tool" capability that encapsulates the complex, long-running workflow of converting a Cloud SQL Free Trial instance into a customized Paid Instance.

User Story:

"As an AI Agent or Console User, I want to 'Upgrade and Customize' instance X in one command, so that I don't have to manually wait 15 minutes and then remember to apply my settings."

Out of Scope:

General purpose arbitrary SQL queries (this is strictly for infrastructure management).
Data migration (this is an in-place upgrade).
2. Tool Definition
Tool Name: cloudsql_upgrade_and_customize Description: "Upgrades a Cloud SQL Free Trial instance to a paid instance and strictly applies a new configuration (tier, flags, backups) immediately after the upgrade completes."

Input Schema
{
  "project_id": "string (required)",
  "instance_id": "string (required)",
  "target_configuration": {
    "tier": "string (optional, e.g., 'db-custom-2-8192')",
    "availability_type": "string (optional, enum: ['ZONAL', 'REGIONAL'])",
    "backup_configuration": {
      "enabled": "boolean",
      "start_time": "string (HH:MM)"
    },
    "database_flags": [
      { "name": "string", "value": "string" }
    ]
  }
}
3. Orchestration Logic (The "Three-Step")
The tool execution must follow this strict sequence.

Phase 1: The Upgrade Trigger
Action: Initiate the promotion of the Free Trial instance.
API Endpoint: POST https://sqladmin.googleapis.com/sql/v1beta4/projects/{project}/instances/{instance}/upgradeFreeTrial
Method: sqlAdminService.Instances.UpgradeFreeTrial
Boundary Condition:
If API returns 400/403 (e.g., "Not a free trial", "Permission denied"): FAIL FAST and return specific error to user.
Success: Capture the name (Operation ID) from the response.
Phase 2: The Wait (Polling Loop)
Action: Wait for the upgrade to finalize. This is a control plane operation that may take 5-15 minutes.
API Endpoint: GET https://sqladmin.googleapis.com/sql/v1beta4/projects/{project}/operations/{operation}
Method: sqlAdminService.Operations.Get
Logic:
Loop every 10 seconds.
Check status field.
Boundary Conditions:
Success: status == "DONE" AND 
error
 field is empty. -> Proceed to Phase 3.
Failure: status == "DONE" AND 
error
 is present. -> STOP. Return error: "Upgrade failed during backend provisioning: {error_details}".
Timeout: If loop exceeds 20 minutes, STOP. Return error: "Operation timed out. Please check console manually."
Phase 3: The Customization (Patch)
Action: Apply the user's desired configuration (Edition, Machine Type, HA, etc.).
API Endpoint: PATCH https://sqladmin.googleapis.com/sql/v1beta4/projects/{project}/instances/{instance}
Method: sqlAdminService.Instances.Patch
Payload Construction:
Map target_configuration.tier -> settings.tier
Map target_configuration.availability_type -> settings.availabilityType
Crucial: Use PATCH semantics (update mask) to avoid overwriting unrelated settings.
Boundary Conditions:
Success: API returns a new Operation ID. (Tool can optionally return success immediately here, or wait again. Decision: Return Success immediately with the message "Upgrade complete. Customization started (Op ID: X).")
Failure: If Patch fails (e.g., "Invalid tier for this region"), return: "Upgrade succeeded, but Customization failed: {error}". Note: The instance is still paid/upgraded, just not customized. The error message must make this partial success clear.
4. Error Handling Strategy (Graceful Degradation)
Idempotency: If the tool is called on an instance that is already paid, Phase 1 will fail. The tool should detect this error ("Instance is not a free trial") and Skip to Phase 3 automatically. ("Instance is already upgraded; proceeding to apply customization.")
Auth: The tool assumes it runs with Editor or Owner permissions on the Project.
5. Security & Safety
Validation: The tool must reject "dangerous" configs if necessary (though Cloud SQL API validation is usually sufficient).
Visibility: All operations (Upgrade, Patch) are logged to Cloud Audit Logs by the API backend automatically.