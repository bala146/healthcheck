import paramiko
import time
import re
from typing import Dict, Optional, Tuple, List

class SSHClient:
    def __init__(self, hostname: str, port: int = 22, username: str = "root",
                 password: str = None, ssh_key_path: str = None,
                 use_sudo: bool = False, sudo_password: str = None):
        self.hostname = hostname
        self.port = port
        self.username = username
        self.password = password
        self.ssh_key_path = ssh_key_path
        self.use_sudo = use_sudo
        self.sudo_password = sudo_password
        self.client = None
        self.connected = False
        self.error = None
    
    def connect(self) -> bool:
        try:
            self.client = paramiko.SSHClient()
            self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            connect_kwargs = {
                "hostname": self.hostname,
                "port": self.port,
                "username": self.username,
                "timeout": 15,
                "banner_timeout": 30,
                "auth_timeout": 30
            }
            
            if self.ssh_key_path:
                connect_kwargs["key_filename"] = self.ssh_key_path
            elif self.password:
                connect_kwargs["password"] = self.password
            
            self.client.connect(**connect_kwargs)
            self.connected = True
            return True
            
        except Exception as e:
            self.error = str(e)
            self.connected = False
            return False
    
    def disconnect(self):
        if self.client:
            self.client.close()
            self.connected = False
    
    def execute_command(self, command: str, use_sudo: bool = False) -> Tuple[str, str, int]:
        if not self.connected or not self.client:
            return "", "Not connected", 1
        
        try:
            if use_sudo and self.use_sudo and self.sudo_password:
                command = f"echo '{self.sudo_password}' | sudo -S {command}"
            elif use_sudo and self.use_sudo:
                command = f"sudo {command}"
            
            stdin, stdout, stderr = self.client.exec_command(command, timeout=30)
            exit_code = stdout.channel.recv_exit_status()
            
            output = stdout.read().decode('utf-8', errors='replace').strip()
            error = stderr.read().decode('utf-8', errors='replace').strip()
            
            return output, error, exit_code
            
        except Exception as e:
            return "", str(e), 1
    
    def run_health_checks(self, commands: List[Dict]) -> Dict:
        results = {
            "success": False,
            "error": None,
            "data": {}
        }
        
        if not self.connected:
            results["error"] = self.error or "Not connected"
            return results
        
        try:
            for cmd in commands:
                if not cmd.get('enabled', True):
                    continue
                
                cmd_name = cmd['name']
                cmd_text = cmd['command']
                use_sudo = cmd.get('requires_sudo', False)
                
                output, error, code = self.execute_command(cmd_text, use_sudo=use_sudo)
                results["data"][cmd_name] = {
                    "output": output,
                    "error": error,
                    "exit_code": code,
                    "command": cmd_text
                }
            
            results["success"] = True
            
        except Exception as e:
            results["error"] = str(e)
        
        return results


def calculate_health_score(cpu_percent: float, memory_percent: float, 
                           disk_percent: float, load_1m: float) -> int:
    """Calculate a health score from 0-1000 based on system metrics.
    
    Score breakdown (each out of 250):
    - CPU: 250 - (cpu_usage * 2.5)
    - Memory: 250 - (mem_usage * 2.5)
    - Disk: 250 - (disk_usage * 2.5)
    - Load: 250 - min(load_avg * 50, 250)
    """
    # CPU score (0-250)
    cpu_score = max(0, 250 - (cpu_percent * 2.5))
    
    # Memory score (0-250)
    mem_score = max(0, 250 - (memory_percent * 2.5))
    
    # Disk score (0-250)
    disk_score = max(0, 250 - (disk_percent * 2.5))
    
    # Load score (0-250) - assuming 4+ load is bad
    load_score = max(0, 250 - min(load_1m * 50, 250))
    
    total_score = int(cpu_score + mem_score + disk_score + load_score)
    return min(1000, max(0, total_score))


def get_score_label(score: int) -> str:
    if score >= 800:
        return "excellent"
    elif score >= 600:
        return "good"
    elif score >= 400:
        return "fair"
    elif score >= 200:
        return "poor"
    else:
        return "critical"


def parse_memory(output: str) -> Dict:
    """Parse free -m output"""
    data = {"total": 0, "used": 0, "free": 0, "percent": 0}
    try:
        lines = output.strip().split('\n')
        for line in lines:
            if line.startswith('Mem:'):
                parts = line.split()
                if len(parts) >= 4:
                    data["total"] = int(parts[1])
                    data["used"] = int(parts[2])
                    data["free"] = int(parts[3])
                    if data["total"] > 0:
                        data["percent"] = round((data["used"] / data["total"]) * 100, 2)
                break
    except:
        pass
    return data


def parse_disk(output: str) -> Dict:
    """Parse df -h output"""
    data = {"filesystems": [], "max_percent": 0}
    try:
        lines = output.strip().split('\n')[1:]  # Skip header
        for line in lines:
            parts = line.split()
            if len(parts) >= 6:
                percent_str = parts[4].replace('%', '')
                try:
                    percent = int(percent_str)
                    data["filesystems"].append({
                        "filesystem": parts[0],
                        "size": parts[1],
                        "used": parts[2],
                        "available": parts[3],
                        "percent": percent,
                        "mount": parts[5]
                    })
                    data["max_percent"] = max(data["max_percent"], percent)
                except:
                    pass
    except:
        pass
    return data


def parse_uptime(output: str) -> Dict:
    """Parse uptime output"""
    data = {"uptime": output.strip(), "load_1m": None, "load_5m": None, "load_15m": None}
    try:
        # Extract load averages
        load_match = re.search(r'load average[s]?:\s*([\d.]+),?\s*([\d.]+)?,?\s*([\d.]+)?', output)
        if load_match:
            data["load_1m"] = float(load_match.group(1))
            if load_match.group(2):
                data["load_5m"] = float(load_match.group(2))
            if load_match.group(3):
                data["load_15m"] = float(load_match.group(3))
    except:
        pass
    return data


def parse_loadavg(output: str) -> Dict:
    """Parse /proc/loadavg output"""
    data = {"load_1m": 0, "load_5m": 0, "load_15m": 0}
    try:
        parts = output.strip().split()
        if len(parts) >= 3:
            data["load_1m"] = float(parts[0])
            data["load_5m"] = float(parts[1])
            data["load_15m"] = float(parts[2])
    except:
        pass
    return data


def parse_vmstat(output: str) -> Dict:
    """Parse vmstat output"""
    data = {"r": 0, "b": 0, "us": 0, "sy": 0, "id": 0, "wa": 0}
    try:
        parts = output.strip().split()
        if len(parts) >= 15:
            data = {
                "r": int(parts[0]),      # runnable processes
                "b": int(parts[1]),      # blocked processes
                "swpd": int(parts[2]),   # swapped memory
                "free": int(parts[3]),   # free memory
                "buff": int(parts[4]),   # buffer cache
                "cache": int(parts[5]),  # page cache
                "si": int(parts[6]),     # swap in
                "so": int(parts[7]),     # swap out
                "bi": int(parts[8]),     # blocks in
                "bo": int(parts[9]),     # blocks out
                "in": int(parts[10]),    # interrupts
                "cs": int(parts[11]),    # context switches
                "us": int(parts[12]),    # user CPU
                "sy": int(parts[13]),   # system CPU
                "id": int(parts[14]),    # idle CPU
                "wa": int(parts[15]) if len(parts) > 15 else 0  # wait IO
            }
    except:
        pass
    return data


def parse_iostat(output: str) -> Dict:
    """Parse iostat output"""
    data = {"devices": []}
    try:
        lines = output.strip().split('\n')
        for line in lines:
            if line.startswith('Device') or line.startswith('Linux'):
                continue
            parts = line.split()
            if len(parts) >= 6 and not parts[0].startswith('avg'):
                try:
                    data["devices"].append({
                        "device": parts[0],
                        "rrqm": float(parts[1]) if len(parts) > 1 else 0,
                        "wrqm": float(parts[2]) if len(parts) > 2 else 0,
                        "r": float(parts[3]) if len(parts) > 3 else 0,
                        "w": float(parts[4]) if len(parts) > 4 else 0,
                        "rkB": float(parts[5]) if len(parts) > 5 else 0,
                        "wkB": float(parts[6]) if len(parts) > 6 else 0,
                        "avgrq": float(parts[7]) if len(parts) > 7 else 0,
                        "avgqu": float(parts[8]) if len(parts) > 8 else 0,
                        "await": float(parts[9]) if len(parts) > 9 else 0,
                        "r_await": float(parts[10]) if len(parts) > 10 else 0,
                        "w_await": float(parts[11]) if len(parts) > 11 else 0,
                        "svctm": float(parts[12]) if len(parts) > 12 else 0,
                        "util": float(parts[13]) if len(parts) > 13 else 0
                    })
                except:
                    pass
    except:
        pass
    return data


def parse_top_processes(output: str) -> list:
    """Parse ps aux output"""
    processes = []
    try:
        lines = output.strip().split('\n')[1:]  # Skip header
        for line in lines:
            parts = line.split(None, 10)
            if len(parts) >= 11:
                try:
                    processes.append({
                        "user": parts[0],
                        "pid": parts[1],
                        "cpu": float(parts[2]),
                        "mem": float(parts[3]),
                        "vsz": parts[4],
                        "rss": parts[5],
                        "tty": parts[6],
                        "stat": parts[7],
                        "start": parts[8],
                        "time": parts[9],
                        "command": parts[10]
                    })
                except:
                    pass
    except:
        pass
    return processes
