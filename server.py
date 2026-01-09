#!/usr/bin/env python3
"""
MCP Server for Cloud SQL Free Trial Upgrade and Customization
"""
import asyncio
import json
import logging
import time
from typing import Any, Dict, Optional

from google.oauth2 import service_account
from google.auth import default
from googleapiclient import discovery
from googleapiclient.errors import HttpError
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Initialize the MCP server
app = Server("cloudsql-upgrade-server")

# Global SQL Admin service
sql_service = None


def get_sql_service():
    """Initialize and return the SQL Admin API service."""
    global sql_service
    if sql_service is None:
        credentials, project = default()
        sql_service = discovery.build('sqladmin', 'v1beta4', credentials=credentials)
    return sql_service


async def upgrade_free_trial(project_id: str, instance_id: str) -> Dict[str, Any]:
    """
    Phase 1: Trigger the Free Trial upgrade.
    Returns the operation details.
    """
    logger.info(f"Phase 1: Initiating upgrade for instance {instance_id}")

    try:
        service = get_sql_service()
        request = service.instances().upgradeFreeTrial(
            project=project_id,
            instance=instance_id
        )
        operation = request.execute()
        logger.info(f"Upgrade initiated. Operation ID: {operation.get('name')}")
        return operation
    except HttpError as e:
        error_content = json.loads(e.content.decode('utf-8'))
        error_message = error_content.get('error', {}).get('message', str(e))

        # Check if instance is already upgraded
        if 'not a free trial' in error_message.lower() or 'already' in error_message.lower():
            logger.info("Instance is already upgraded. Skipping to customization.")
            return {"alreadyUpgraded": True}

        raise Exception(f"Failed to upgrade instance: {error_message}")


async def wait_for_operation(project_id: str, operation_name: str, timeout_minutes: int = 20) -> None:
    """
    Phase 2: Poll the operation until it completes.
    Raises an exception if the operation fails or times out.
    """
    logger.info(f"Phase 2: Waiting for operation {operation_name} to complete")

    service = get_sql_service()
    start_time = time.time()
    timeout_seconds = timeout_minutes * 60

    while True:
        elapsed = time.time() - start_time
        if elapsed > timeout_seconds:
            raise Exception(f"Operation timed out after {timeout_minutes} minutes. Check console manually.")

        try:
            request = service.operations().get(
                project=project_id,
                operation=operation_name
            )
            operation = request.execute()

            status = operation.get('status')
            logger.info(f"Operation status: {status}")

            if status == 'DONE':
                # Check for errors
                if 'error' in operation and operation['error']:
                    error_details = operation['error']
                    raise Exception(f"Upgrade failed during backend provisioning: {error_details}")

                logger.info("Operation completed successfully")
                return

            # Wait before polling again
            await asyncio.sleep(10)

        except HttpError as e:
            raise Exception(f"Failed to check operation status: {str(e)}")


async def customize_instance(project_id: str, instance_id: str, target_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Phase 3: Apply the desired configuration to the instance.
    Returns the customization operation details.
    """
    logger.info(f"Phase 3: Applying customization to instance {instance_id}")

    # Build the settings object from target_config
    settings = {}

    if 'tier' in target_config:
        settings['tier'] = target_config['tier']

    if 'availability_type' in target_config:
        settings['availabilityType'] = target_config['availability_type']

    if 'backup_configuration' in target_config:
        backup_config = target_config['backup_configuration']
        settings['backupConfiguration'] = {
            'enabled': backup_config.get('enabled', True),
            'startTime': backup_config.get('start_time', '02:00')
        }

    if 'database_flags' in target_config:
        settings['databaseFlags'] = target_config['database_flags']

    if not settings:
        logger.info("No customization settings provided. Skipping Phase 3.")
        return {"skipped": True}

    try:
        service = get_sql_service()
        body = {
            'settings': settings
        }

        request = service.instances().patch(
            project=project_id,
            instance=instance_id,
            body=body
        )
        operation = request.execute()

        logger.info(f"Customization initiated. Operation ID: {operation.get('name')}")
        return operation

    except HttpError as e:
        error_content = json.loads(e.content.decode('utf-8'))
        error_message = error_content.get('error', {}).get('message', str(e))
        raise Exception(f"Upgrade succeeded, but customization failed: {error_message}")


@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available tools."""
    return [
        Tool(
            name="cloudsql_upgrade_and_customize",
            description=(
                "Upgrades a Cloud SQL Free Trial instance to a paid instance and applies "
                "a new configuration (tier, flags, backups) immediately after the upgrade completes. "
                "This is a long-running operation that may take 5-20 minutes."
            ),
            inputSchema={
                "type": "object",
                "required": ["project_id", "instance_id"],
                "properties": {
                    "project_id": {
                        "type": "string",
                        "description": "GCP Project ID containing the Cloud SQL instance"
                    },
                    "instance_id": {
                        "type": "string",
                        "description": "Cloud SQL instance identifier"
                    },
                    "target_configuration": {
                        "type": "object",
                        "description": "Configuration to apply after upgrade",
                        "properties": {
                            "tier": {
                                "type": "string",
                                "description": "Machine type (e.g., 'db-custom-2-8192')"
                            },
                            "availability_type": {
                                "type": "string",
                                "enum": ["ZONAL", "REGIONAL"],
                                "description": "High availability configuration"
                            },
                            "backup_configuration": {
                                "type": "object",
                                "properties": {
                                    "enabled": {
                                        "type": "boolean",
                                        "description": "Enable automated backups"
                                    },
                                    "start_time": {
                                        "type": "string",
                                        "description": "Backup start time in HH:MM format"
                                    }
                                }
                            },
                            "database_flags": {
                                "type": "array",
                                "description": "Database flags to set",
                                "items": {
                                    "type": "object",
                                    "required": ["name", "value"],
                                    "properties": {
                                        "name": {"type": "string"},
                                        "value": {"type": "string"}
                                    }
                                }
                            }
                        }
                    }
                }
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls."""
    if name != "cloudsql_upgrade_and_customize":
        raise ValueError(f"Unknown tool: {name}")

    project_id = arguments.get("project_id")
    instance_id = arguments.get("instance_id")
    target_config = arguments.get("target_configuration", {})

    if not project_id or not instance_id:
        raise ValueError("project_id and instance_id are required")

    try:
        # Phase 1: Upgrade
        upgrade_result = await upgrade_free_trial(project_id, instance_id)

        # Phase 2: Wait (unless already upgraded)
        if not upgrade_result.get("alreadyUpgraded"):
            operation_name = upgrade_result.get('name')
            await wait_for_operation(project_id, operation_name)
            message = "Upgrade completed successfully."
        else:
            message = "Instance is already upgraded. Proceeding to apply customization."

        # Phase 3: Customize
        customize_result = await customize_instance(project_id, instance_id, target_config)

        if customize_result.get("skipped"):
            final_message = f"{message} No customization settings provided."
        else:
            customize_op_id = customize_result.get('name')
            final_message = f"{message} Customization started (Operation ID: {customize_op_id})."

        return [TextContent(
            type="text",
            text=final_message
        )]

    except Exception as e:
        logger.error(f"Error during upgrade and customization: {str(e)}")
        return [TextContent(
            type="text",
            text=f"Error: {str(e)}"
        )]


async def main():
    """Run the MCP server."""
    logger.info("Starting Cloud SQL Upgrade MCP Server")
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
