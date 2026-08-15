import sqlite3
import json
from datetime import datetime
from typing import List, Dict, Optional
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "healthcheck.db")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS servers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            hostname TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            port INTEGER DEFAULT 22,
            username TEXT DEFAULT 'root',
            use_sudo INTEGER DEFAULT 0,
            sudo_password TEXT,
            ssh_key_path TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS health_checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            server_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            summary TEXT,
            health_score INTEGER DEFAULT 0,
            cpu_percent REAL,
            memory_percent REAL,
            disk_percent REAL,
            uptime TEXT,
            load_average TEXT,
            raw_data TEXT,
            executed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (server_id) REFERENCES servers(id)
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS health_check_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            health_check_id INTEGER NOT NULL,
            command_name TEXT NOT NULL,
            command_output TEXT,
            parsed_data TEXT,
            FOREIGN KEY (health_check_id) REFERENCES health_checks(id)
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS commands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            command TEXT NOT NULL,
            description TEXT,
            category TEXT DEFAULT 'system',
            enabled INTEGER DEFAULT 1,
            requires_sudo INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    conn.commit()
    conn.close()
    
    _seed_default_commands()

def _seed_default_commands():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM commands")
    if cursor.fetchone()[0] == 0:
        default_commands = [
            ("System Info", "uname -a", "Operating system and kernel information", "system", 1, 0),
            ("Uptime", "uptime", "System uptime and load averages", "system", 1, 0),
            ("Memory", "free -m", "Memory usage in megabytes", "memory", 1, 0),
            ("Disk Usage", "df -h", "Disk space usage by filesystem", "storage", 1, 0),
            ("CPU Info", "cat /proc/cpuinfo | grep 'model name' | head -1", "CPU model information", "system", 1, 0),
            ("VMStat", "vmstat 1 2 | tail -1", "Virtual memory statistics", "memory", 1, 0),
            ("IOStat", "iostat -x 1 1 2>/dev/null || echo 'iostat not installed'", "I/O statistics for block devices", "storage", 1, 0),
            ("SAR", "sar -u 1 1 2>/dev/null || echo 'sar not installed'", "System activity reporter (CPU)", "system", 1, 0),
            ("Top Processes", "ps aux --sort=-%cpu | head -10", "Top 10 processes by CPU usage", "processes", 1, 0),
            ("Network", "ss -tuln | head -20", "Listening TCP and UDP sockets", "network", 1, 0),
            ("Disk IO", "cat /proc/diskstats | head -5", "Disk I/O statistics from /proc", "storage", 1, 0),
            ("Load Average", "cat /proc/loadavg", "System load averages", "system", 1, 0),
        ]
        cursor.executemany("""
            INSERT INTO commands (name, command, description, category, enabled, requires_sudo)
            VALUES (?, ?, ?, ?, ?, ?)
        """, default_commands)
        conn.commit()
    conn.close()

def add_server(name: str, hostname: str, ip_address: str, port: int = 22, 
               username: str = "root", use_sudo: bool = False, 
               sudo_password: str = None, ssh_key_path: str = None) -> int:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO servers (name, hostname, ip_address, port, username, use_sudo, sudo_password, ssh_key_path)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (name, hostname, ip_address, port, username, int(use_sudo), sudo_password, ssh_key_path))
    server_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return server_id

def get_servers() -> List[Dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM servers ORDER BY created_at DESC")
    servers = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return servers

def get_server(server_id: int) -> Optional[Dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM servers WHERE id = ?", (server_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def delete_server(server_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM health_check_details WHERE health_check_id IN (SELECT id FROM health_checks WHERE server_id = ?)", (server_id,))
    cursor.execute("DELETE FROM health_checks WHERE server_id = ?", (server_id,))
    cursor.execute("DELETE FROM servers WHERE id = ?", (server_id,))
    conn.commit()
    conn.close()

def add_health_check(server_id: int, status: str, summary: str = None,
                     health_score: int = 0,
                     cpu_percent: float = None, memory_percent: float = None,
                     disk_percent: float = None, uptime: str = None,
                     load_average: str = None, raw_data: dict = None) -> int:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO health_checks (server_id, status, summary, health_score, cpu_percent, memory_percent, 
                                   disk_percent, uptime, load_average, raw_data)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (server_id, status, summary, health_score, cpu_percent, memory_percent, 
          disk_percent, uptime, load_average, json.dumps(raw_data) if raw_data else None))
    check_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return check_id

def add_health_check_detail(health_check_id: int, command_name: str, 
                            command_output: str, parsed_data: dict = None):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO health_check_details (health_check_id, command_name, command_output, parsed_data)
        VALUES (?, ?, ?, ?)
    """, (health_check_id, command_name, command_output, json.dumps(parsed_data) if parsed_data else None))
    conn.commit()
    conn.close()

def get_health_checks(server_id: int = None, limit: int = 50) -> List[Dict]:
    conn = get_db()
    cursor = conn.cursor()
    if server_id:
        cursor.execute("""
            SELECT hc.*, s.name as server_name, s.hostname, s.ip_address 
            FROM health_checks hc
            JOIN servers s ON hc.server_id = s.id
            WHERE hc.server_id = ?
            ORDER BY hc.executed_at DESC
            LIMIT ?
        """, (server_id, limit))
    else:
        cursor.execute("""
            SELECT hc.*, s.name as server_name, s.hostname, s.ip_address 
            FROM health_checks hc
            JOIN servers s ON hc.server_id = s.id
            ORDER BY hc.executed_at DESC
            LIMIT ?
        """, (limit,))
    checks = [dict(row) for row in cursor.fetchall()]
    for check in checks:
        if check.get('raw_data'):
            check['raw_data'] = json.loads(check['raw_data'])
    conn.close()
    return checks

def get_health_check_details(health_check_id: int) -> List[Dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM health_check_details WHERE health_check_id = ?
    """, (health_check_id,))
    details = [dict(row) for row in cursor.fetchall()]
    for detail in details:
        if detail.get('parsed_data'):
            detail['parsed_data'] = json.loads(detail['parsed_data'])
    conn.close()
    return details

def get_latest_health_check(server_id: int) -> Optional[Dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT hc.*, s.name as server_name, s.hostname, s.ip_address 
        FROM health_checks hc
        JOIN servers s ON hc.server_id = s.id
        WHERE hc.server_id = ?
        ORDER BY hc.executed_at DESC
        LIMIT 1
    """, (server_id,))
    row = cursor.fetchone()
    if row:
        check = dict(row)
        if check.get('raw_data'):
            check['raw_data'] = json.loads(check['raw_data'])
        conn.close()
        return check
    conn.close()
    return None

# Commands management
def get_commands(enabled_only: bool = False) -> List[Dict]:
    conn = get_db()
    cursor = conn.cursor()
    if enabled_only:
        cursor.execute("SELECT * FROM commands WHERE enabled = 1 ORDER BY category, name")
    else:
        cursor.execute("SELECT * FROM commands ORDER BY category, name")
    commands = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return commands

def get_command(command_id: int) -> Optional[Dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM commands WHERE id = ?", (command_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def add_command(name: str, command: str, description: str = None, 
                category: str = "system", enabled: bool = True, requires_sudo: bool = False) -> int:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO commands (name, command, description, category, enabled, requires_sudo)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (name, command, description, category, int(enabled), int(requires_sudo)))
    cmd_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return cmd_id

def update_command(command_id: int, name: str = None, command: str = None, 
                   description: str = None, category: str = None, 
                   enabled: bool = None, requires_sudo: bool = None) -> bool:
    conn = get_db()
    cursor = conn.cursor()
    
    updates = []
    params = []
    if name is not None:
        updates.append("name = ?")
        params.append(name)
    if command is not None:
        updates.append("command = ?")
        params.append(command)
    if description is not None:
        updates.append("description = ?")
        params.append(description)
    if category is not None:
        updates.append("category = ?")
        params.append(category)
    if enabled is not None:
        updates.append("enabled = ?")
        params.append(int(enabled))
    if requires_sudo is not None:
        updates.append("requires_sudo = ?")
        params.append(int(requires_sudo))
    
    if not updates:
        conn.close()
        return False
    
    params.append(command_id)
    cursor.execute(f"UPDATE commands SET {', '.join(updates)} WHERE id = ?", params)
    conn.commit()
    conn.close()
    return True

def delete_command(command_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM commands WHERE id = ?", (command_id,))
    conn.commit()
    conn.close()

def toggle_command(command_id: int) -> bool:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE commands SET enabled = NOT enabled WHERE id = ?", (command_id,))
    conn.commit()
    conn.close()
    return True

init_db()
