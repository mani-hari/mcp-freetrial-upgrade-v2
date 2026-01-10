# mcp-freetrial-upgrade-v2

MCP Server for Cloud SQL Free Trial Upgrade and Customization

## Quick Start

### 1. Setup (SSH into GCP Instance)

```bash
# Install Python dependencies
pip3 install -r requirements.txt

# Make scripts executable
chmod +x server.py test_client.py
```

### 2. Authentication

The server uses Application Default Credentials (ADC). On GCP Compute Engine/Cloud Shell, auth is automatic. Otherwise:

```bash
gcloud auth application-default login
```

### 3. Run the Interactive Test Client

```bash
python3 test_client.py
```

The script will prompt you for:
- **Project ID** (required)
- **Instance ID** (required)
- **Machine Tier** (optional) - Shows common tier options to choose from
- **Availability Type** (optional) - Choose between `ZONAL` or `REGIONAL`

### 4. Example Usage

```
Enter GCP Project ID: my-project-123
Enter Cloud SQL Instance ID: my-free-trial-instance

--- Optional Configuration ---
Press Enter to skip any optional parameter

Common Machine Tiers:
  - db-f1-micro      (Shared-core, 0.6GB RAM)
  - db-g1-small      (Shared-core, 1.7GB RAM)
  - db-n1-standard-1 (1 vCPU, 3.75GB RAM)
  - db-n1-standard-2 (2 vCPU, 7.5GB RAM)
  - db-n1-standard-4 (4 vCPU, 15GB RAM)
  - db-custom-2-8192 (2 vCPU, 8GB RAM - Custom)
  - db-custom-4-16384 (4 vCPU, 16GB RAM - Custom)

Machine tier: db-custom-2-8192

Availability Types:
  - ZONAL    (Single zone, lower cost)
  - REGIONAL (Multi-zone HA, higher availability)

Availability type: REGIONAL

Proceed with upgrade? (y/n): y
```

## How It Works

The tool follows a strict three-phase process:

1. **Phase 1: Upgrade Trigger** - Initiates free trial → paid instance conversion
2. **Phase 2: Wait** - Polls the operation (5-20 minutes) until upgrade completes
3. **Phase 3: Customization** - Applies your configuration (machine tier, availability type)

## Idempotency

If the instance is already upgraded, Phase 1 is skipped and customization is applied directly.

## Error Handling

- **Phase 1 Failure**: Returns specific error (e.g., "Not a free trial")
- **Phase 2 Timeout**: Fails after 20 minutes with manual check instructions
- **Phase 3 Failure**: Reports partial success (instance upgraded but not customized)

## Requirements

- Python 3.8+
- GCP Project with Cloud SQL Admin API enabled
- Permissions: `roles/cloudsql.admin` or equivalent
- Running on GCP instance (Compute Engine, Cloud Shell) or with ADC configured

---

## Design Document: Cloud SQL Managed Upgrade MCP Tool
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