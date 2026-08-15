from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional, List
import uvicorn
import os

from database import (
    add_server, get_servers, get_server, delete_server,
    add_health_check, add_health_check_detail, get_health_checks,
    get_health_check_details, get_latest_health_check,
    get_commands, get_command, add_command, update_command, delete_command, toggle_command
)
from ssh_client import (
    SSHClient, parse_memory, parse_disk, parse_uptime,
    parse_loadavg, parse_vmstat, parse_iostat, parse_top_processes,
    calculate_health_score, get_score_label
)

app = FastAPI(title="Linux Server Health Check", version="2.0.0")

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


class ServerCreate(BaseModel):
    name: str
    hostname: str
    ip_address: str
    port: int = 22
    username: str = "root"
    use_sudo: bool = False
    sudo_password: Optional[str] = None
    ssh_key_path: Optional[str] = None


class ServerUpdate(BaseModel):
    name: Optional[str] = None
    hostname: Optional[str] = None
    ip_address: Optional[str] = None
    port: Optional[int] = None
    username: Optional[str] = None
    use_sudo: Optional[bool] = None
    sudo_password: Optional[str] = None
    ssh_key_path: Optional[str] = None


class SSHTestRequest(BaseModel):
    ip_address: str
    port: int = 22
    username: str = "root"
    password: Optional[str] = None
    ssh_key_path: Optional[str] = None
    use_sudo: bool = False
    sudo_password: Optional[str] = None


class CommandCreate(BaseModel):
    name: str
    command: str
    description: Optional[str] = None
    category: str = "system"
    enabled: bool = True
    requires_sudo: bool = False


class CommandUpdate(BaseModel):
    name: Optional[str] = None
    command: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    enabled: Optional[bool] = None
    requires_sudo: Optional[bool] = None


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


# ===== SERVER ENDPOINTS =====

@app.post("/api/servers")
async def create_server_endpoint(server: ServerCreate):
    try:
        server_id = add_server(
            name=server.name,
            hostname=server.hostname,
            ip_address=server.ip_address,
            port=server.port,
            username=server.username,
            use_sudo=server.use_sudo,
            sudo_password=server.sudo_password,
            ssh_key_path=server.ssh_key_path
        )
        return {"success": True, "id": server_id, "message": "Server added successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/servers")
async def list_servers():
    try:
        servers = get_servers()
        for server in servers:
            server.pop('sudo_password', None)
        return {"success": True, "servers": servers}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/servers/{server_id}")
async def get_server_info(server_id: int):
    try:
        server = get_server(server_id)
        if not server:
            raise HTTPException(status_code=404, detail="Server not found")
        server.pop('sudo_password', None)
        return {"success": True, "server": server}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/servers/{server_id}")
async def remove_server(server_id: int):
    try:
        delete_server(server_id)
        return {"success": True, "message": "Server deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/servers/{server_id}/test-connection")
async def test_server_connection(server_id: int):
    try:
        server = get_server(server_id)
        if not server:
            raise HTTPException(status_code=404, detail="Server not found")
        
        ssh = SSHClient(
            hostname=server['ip_address'],
            port=server['port'],
            username=server['username'],
            password=server.get('sudo_password'),
            ssh_key_path=server.get('ssh_key_path'),
            use_sudo=bool(server.get('use_sudo')),
            sudo_password=server.get('sudo_password')
        )
        
        connected = ssh.connect()
        if connected:
            output, error, code = ssh.execute_command("uname -a")
            ssh.disconnect()
            return {
                "success": True,
                "connected": True,
                "system_info": output,
                "message": "Connection successful"
            }
        else:
            return {
                "success": False,
                "connected": False,
                "message": ssh.error or "Connection failed"
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/test-ssh")
async def test_ssh_connection(request: SSHTestRequest):
    try:
        ssh = SSHClient(
            hostname=request.ip_address,
            port=request.port,
            username=request.username,
            password=request.password,
            ssh_key_path=request.ssh_key_path,
            use_sudo=request.use_sudo,
            sudo_password=request.sudo_password
        )
        
        connected = ssh.connect()
        if connected:
            output, error, code = ssh.execute_command("uname -a")
            ssh.disconnect()
            return {
                "success": True,
                "connected": True,
                "system_info": output,
                "message": "Connection successful"
            }
        else:
            return {
                "success": False,
                "connected": False,
                "message": ssh.error or "Connection failed"
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ===== HEALTH CHECK ENDPOINTS =====

@app.post("/api/servers/{server_id}/health-check")
async def run_health_check(server_id: int):
    try:
        server = get_server(server_id)
        if not server:
            raise HTTPException(status_code=404, detail="Server not found")
        
        ssh = SSHClient(
            hostname=server['ip_address'],
            port=server['port'],
            username=server['username'],
            password=server.get('sudo_password'),
            ssh_key_path=server.get('ssh_key_path'),
            use_sudo=bool(server.get('use_sudo')),
            sudo_password=server.get('sudo_password')
        )
        
        connected = ssh.connect()
        if not connected:
            return {
                "success": False,
                "message": ssh.error or "Connection failed"
            }
        
        # Get enabled commands from DB
        commands = get_commands(enabled_only=True)
        
        results = ssh.run_health_checks(commands)
        ssh.disconnect()
        
        if not results["success"]:
            return {
                "success": False,
                "message": results["error"] or "Health check failed"
            }
        
        # Parse the data
        parsed_data = {}
        
        # Parse memory
        mem_data = parse_memory(results["data"].get("Memory", {}).get("output", ""))
        parsed_data["memory"] = mem_data
        
        # Parse disk
        disk_data = parse_disk(results["data"].get("Disk Usage", {}).get("output", ""))
        parsed_data["disk"] = disk_data
        
        # Parse uptime
        uptime_data = parse_uptime(results["data"].get("Uptime", {}).get("output", ""))
        parsed_data["uptime"] = uptime_data
        
        # Parse loadavg
        loadavg_data = parse_loadavg(results["data"].get("Load Average", {}).get("output", ""))
        parsed_data["loadavg"] = loadavg_data
        
        # Parse vmstat
        vmstat_data = parse_vmstat(results["data"].get("VMStat", {}).get("output", ""))
        parsed_data["vmstat"] = vmstat_data
        
        # Parse iostat
        iostat_data = parse_iostat(results["data"].get("IOStat", {}).get("output", ""))
        parsed_data["iostat"] = iostat_data
        
        # Parse top processes
        top_processes = parse_top_processes(results["data"].get("Top Processes", {}).get("output", ""))
        parsed_data["top_processes"] = top_processes
        
        # Calculate summary metrics
        cpu_percent = 100 - vmstat_data.get("id", 0)
        memory_percent = mem_data.get("percent", 0)
        disk_percent = disk_data.get("max_percent", 0)
        load_1m = loadavg_data.get("load_1m", 0)
        
        # Calculate health score (0-1000)
        health_score = calculate_health_score(cpu_percent, memory_percent, disk_percent, load_1m)
        score_label = get_score_label(health_score)
        
        # Determine status
        status = score_label
        issues = []
        if cpu_percent > 80:
            issues.append(f"High CPU usage: {cpu_percent}%")
        if memory_percent > 85:
            issues.append(f"High memory usage: {memory_percent}%")
        if disk_percent > 85:
            issues.append(f"High disk usage: {disk_percent}%")
        if load_1m > 4:
            issues.append(f"High load average: {load_1m}")
        
        summary = "All systems normal" if not issues else "; ".join(issues)
        
        # Save to database
        check_id = add_health_check(
            server_id=server_id,
            status=status,
            summary=summary,
            health_score=health_score,
            cpu_percent=cpu_percent,
            memory_percent=memory_percent,
            disk_percent=disk_percent,
            uptime=uptime_data.get("uptime"),
            load_average=f"{loadavg_data.get('load_1m', 0)}/{loadavg_data.get('load_5m', 0)}/{loadavg_data.get('load_15m', 0)}",
            raw_data=parsed_data
        )
        
        # Save command details
        for command_name, command_data in results["data"].items():
            add_health_check_detail(
                health_check_id=check_id,
                command_name=command_name,
                command_output=command_data["output"],
                parsed_data=parsed_data.get(command_name, {})
            )
        
        return {
            "success": True,
            "health_check_id": check_id,
            "status": status,
            "health_score": health_score,
            "summary": summary,
            "data": parsed_data
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/servers/{server_id}/health-checks")
async def list_health_checks(server_id: int, limit: int = 50):
    try:
        checks = get_health_checks(server_id=server_id, limit=limit)
        return {"success": True, "health_checks": checks}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/health-checks")
async def list_all_health_checks(limit: int = 50):
    try:
        checks = get_health_checks(limit=limit)
        return {"success": True, "health_checks": checks}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/health-checks/{check_id}/details")
async def get_check_details(check_id: int):
    try:
        details = get_health_check_details(check_id)
        return {"success": True, "details": details}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/servers/{server_id}/latest")
async def get_latest_check(server_id: int):
    try:
        check = get_latest_health_check(server_id)
        if not check:
            return {"success": True, "health_check": None}
        return {"success": True, "health_check": check}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/dashboard/stats")
async def get_dashboard_stats():
    try:
        servers = get_servers()
        checks = get_health_checks(limit=1000)
        
        total_servers = len(servers)
        healthy_count = sum(1 for c in checks if c.get('status') == 'excellent' or c.get('status') == 'good')
        warning_count = sum(1 for c in checks if c.get('status') == 'fair')
        critical_count = sum(1 for c in checks if c.get('status') == 'poor' or c.get('status') == 'critical')
        
        # Get latest check per server
        latest_checks = []
        server_ids = set(c['server_id'] for c in checks)
        for sid in server_ids:
            check = get_latest_health_check(sid)
            if check:
                latest_checks.append(check)
        
        # Calculate average health score
        avg_score = 0
        if latest_checks:
            avg_score = round(sum(c.get('health_score', 0) for c in latest_checks) / len(latest_checks))
        
        return {
            "success": True,
            "stats": {
                "total_servers": total_servers,
                "healthy": healthy_count,
                "warning": warning_count,
                "critical": critical_count,
                "avg_score": avg_score,
                "latest_checks": latest_checks
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ===== COMMANDS MANAGEMENT ENDPOINTS =====

@app.get("/api/commands")
async def list_commands(enabled_only: bool = False):
    try:
        commands = get_commands(enabled_only=enabled_only)
        return {"success": True, "commands": commands}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/commands")
async def create_command(cmd: CommandCreate):
    try:
        cmd_id = add_command(
            name=cmd.name,
            command=cmd.command,
            description=cmd.description,
            category=cmd.category,
            enabled=cmd.enabled,
            requires_sudo=cmd.requires_sudo
        )
        return {"success": True, "id": cmd_id, "message": "Command added successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/commands/{command_id}")
async def update_command_endpoint(command_id: int, cmd: CommandUpdate):
    try:
        success = update_command(
            command_id=command_id,
            name=cmd.name,
            command=cmd.command,
            description=cmd.description,
            category=cmd.category,
            enabled=cmd.enabled,
            requires_sudo=cmd.requires_sudo
        )
        if success:
            return {"success": True, "message": "Command updated successfully"}
        else:
            raise HTTPException(status_code=400, detail="No fields to update")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/commands/{command_id}")
async def remove_command(command_id: int):
    try:
        delete_command(command_id)
        return {"success": True, "message": "Command deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/commands/{command_id}/toggle")
async def toggle_command_endpoint(command_id: int):
    try:
        toggle_command(command_id)
        return {"success": True, "message": "Command toggled successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
