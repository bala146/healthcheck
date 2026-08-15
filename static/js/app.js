const app = {
    currentView: 'dashboard',
    servers: [],
    healthChecks: [],
    commands: [],
    charts: {},
    editingCommandId: null,

    init() {
        this.bindEvents();
        this.loadServers();
        this.loadView('dashboard');
    },

    bindEvents() {
        // Sidebar toggle
        document.getElementById('sidebarToggle').addEventListener('click', () => {
            document.getElementById('sidebar').classList.toggle('collapsed');
        });

        // Navigation
        document.querySelectorAll('.nav-item').forEach(item => {
            item.addEventListener('click', (e) => {
                e.preventDefault();
                const view = item.dataset.view;
                this.loadView(view);
                document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
                item.classList.add('active');
            });
        });

        // Add server modal
        document.getElementById('addServerBtn').addEventListener('click', () => {
            this.openModal('addServerModal');
        });

        // Add command modal
        document.getElementById('addCommandBtn').addEventListener('click', () => {
            this.editingCommandId = null;
            document.getElementById('commandModalTitle').textContent = 'Add New Command';
            document.getElementById('commandSubmitBtn').textContent = 'Add Command';
            document.getElementById('commandForm').reset();
            document.getElementById('commandId').value = '';
            this.openModal('commandModal');
        });

        document.querySelectorAll('.modal-close, .modal-overlay').forEach(el => {
            el.addEventListener('click', () => {
                document.querySelectorAll('.modal').forEach(m => m.classList.remove('active'));
            });
        });

        // Sudo toggle
        document.getElementById('useSudo').addEventListener('change', (e) => {
            document.getElementById('sudoPasswordGroup').style.display = e.target.checked ? 'block' : 'none';
        });

        // Add server form
        document.getElementById('addServerForm').addEventListener('submit', (e) => {
            e.preventDefault();
            this.addServer(e.target);
        });

        // Command form
        document.getElementById('commandForm').addEventListener('submit', (e) => {
            e.preventDefault();
            this.saveCommand(e.target);
        });

        // Test connection
        document.getElementById('testConnectionBtn').addEventListener('click', () => {
            this.testConnection();
        });

        // Server search
        document.getElementById('serverSearch').addEventListener('input', (e) => {
            this.filterServers(e.target.value);
        });

        // History filter
        document.getElementById('historyFilter').addEventListener('change', (e) => {
            this.loadHistory(e.target.value);
        });
    },

    loadView(view) {
        this.currentView = view;
        document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
        document.getElementById(view + 'View').classList.add('active');

        const titles = {
            dashboard: 'Dashboard',
            servers: 'Server Inventory',
            'health-checks': 'Run Health Check',
            commands: 'Command Configuration',
            history: 'Health Check History'
        };
        document.getElementById('pageTitle').textContent = titles[view];

        // Update top actions based on view
        const topActions = document.getElementById('topActions');
        if (view === 'commands') {
            topActions.innerHTML = `
                <button class="btn btn-primary" id="addCommandBtnTop">
                    <i class="fas fa-plus"></i> Add Command
                </button>
            `;
            document.getElementById('addCommandBtnTop').addEventListener('click', () => {
                this.editingCommandId = null;
                document.getElementById('commandModalTitle').textContent = 'Add New Command';
                document.getElementById('commandSubmitBtn').textContent = 'Add Command';
                document.getElementById('commandForm').reset();
                document.getElementById('commandId').value = '';
                this.openModal('commandModal');
            });
        } else {
            topActions.innerHTML = `
                <button class="btn btn-primary" id="addServerBtn">
                    <i class="fas fa-plus"></i> Add Server
                </button>
            `;
            document.getElementById('addServerBtn').addEventListener('click', () => {
                this.openModal('addServerModal');
            });
        }

        if (view === 'dashboard') {
            this.loadDashboard();
        } else if (view === 'servers') {
            this.renderServersTable();
        } else if (view === 'health-checks') {
            this.renderHealthCheckServers();
        } else if (view === 'commands') {
            this.loadCommands();
        } else if (view === 'history') {
            this.loadHistory();
        }
    },

    async api(endpoint, options = {}) {
        try {
            const response = await fetch(endpoint, {
                headers: { 'Content-Type': 'application/json' },
                ...options
            });
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.detail || 'Request failed');
            }
            return data;
        } catch (error) {
            this.showToast(error.message, 'error');
            throw error;
        }
    },

    async loadServers() {
        try {
            const data = await this.api('/api/servers');
            this.servers = data.servers || [];
            if (this.currentView === 'servers') this.renderServersTable();
            if (this.currentView === 'health-checks') this.renderHealthCheckServers();
            this.updateHistoryFilter();
        } catch (e) {
            console.error('Failed to load servers:', e);
        }
    },

    async loadCommands() {
        try {
            const data = await this.api('/api/commands');
            this.commands = data.commands || [];
            this.renderCommandsTable();
        } catch (e) {
            console.error('Failed to load commands:', e);
        }
    },

    async loadDashboard() {
        try {
            const data = await this.api('/api/dashboard/stats');
            const stats = data.stats;

            document.getElementById('totalServers').textContent = stats.total_servers;
            document.getElementById('healthyCount').textContent = stats.healthy;
            document.getElementById('warningCount').textContent = stats.warning;
            document.getElementById('criticalCount').textContent = stats.critical;

            this.renderStatusChart(stats);
            this.renderResourceChart(stats.latest_checks || []);
            this.renderRecentChecks(stats.latest_checks || []);
        } catch (e) {
            console.error('Failed to load dashboard:', e);
        }
    },

    renderStatusChart(stats) {
        const ctx = document.getElementById('statusChart');
        if (!ctx) return;

        if (this.charts.status) this.charts.status.destroy();

        this.charts.status = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: ['Healthy', 'Warning', 'Critical'],
                datasets: [{
                    data: [stats.healthy, stats.warning, stats.critical],
                    backgroundColor: ['#10b981', '#f59e0b', '#ef4444'],
                    borderWidth: 0
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: { padding: 20, usePointStyle: true }
                    }
                },
                cutout: '70%'
            }
        });
    },

    renderResourceChart(checks) {
        const ctx = document.getElementById('resourceChart');
        if (!ctx) return;

        if (this.charts.resource) this.charts.resource.destroy();

        const labels = checks.slice(0, 10).map(c => c.server_name || 'Unknown');
        const cpuData = checks.slice(0, 10).map(c => c.cpu_percent || 0);
        const memData = checks.slice(0, 10).map(c => c.memory_percent || 0);
        const diskData = checks.slice(0, 10).map(c => c.disk_percent || 0);

        this.charts.resource = new Chart(ctx, {
            type: 'bar',
            data: {
                labels,
                datasets: [
                    { label: 'CPU %', data: cpuData, backgroundColor: '#6366f1', borderRadius: 4 },
                    { label: 'Memory %', data: memData, backgroundColor: '#3b82f6', borderRadius: 4 },
                    { label: 'Disk %', data: diskData, backgroundColor: '#10b981', borderRadius: 4 }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'bottom', labels: { padding: 20, usePointStyle: true } }
                },
                scales: {
                    y: { beginAtZero: true, max: 100, grid: { color: '#e2e8f0' } },
                    x: { grid: { display: false } }
                }
            }
        });
    },

    renderScoreGauge(score) {
        const maxScore = 1000;
        const radius = 120;
        const circumference = Math.PI * radius;
        const offset = circumference - (score / maxScore) * circumference;
        
        let strokeColor = '#ef4444';
        if (score >= 800) strokeColor = '#10b981';
        else if (score >= 600) strokeColor = '#84cc16';
        else if (score >= 400) strokeColor = '#f59e0b';
        else if (score >= 200) strokeColor = '#f97316';

        return `
            <div class="score-gauge-container">
                <div class="score-gauge">
                    <svg viewBox="0 0 280 180">
                        <!-- Background arcs -->
                        <path d="M 30 150 A 110 110 0 0 1 70 50" fill="none" stroke="#991b1b" stroke-width="18" stroke-linecap="round" opacity="0.3"/>
                        <path d="M 70 50 A 110 110 0 0 1 140 30" fill="none" stroke="#92400e" stroke-width="18" stroke-linecap="round" opacity="0.3"/>
                        <path d="M 140 30 A 110 110 0 0 1 210 50" fill="none" stroke="#65a30d" stroke-width="18" stroke-linecap="round" opacity="0.3"/>
                        <path d="M 210 50 A 110 110 0 0 1 250 150" fill="none" stroke="#059669" stroke-width="18" stroke-linecap="round" opacity="0.3"/>
                        
                        <!-- Value arc -->
                        <path id="scoreArc" d="M 30 150 A 110 110 0 0 1 250 150" 
                              fill="none" stroke="${strokeColor}" stroke-width="18" 
                              stroke-linecap="round" 
                              stroke-dasharray="${circumference}"
                              stroke-dashoffset="${offset}"
                              style="transition: stroke-dashoffset 1s ease, stroke 0.5s ease;"/>
                    </svg>
                    <div class="gauge-arc-labels">
                        <span class="gauge-arc-label poor">Poor</span>
                        <span class="gauge-arc-label fair">Fair</span>
                        <span class="gauge-arc-label good">Good</span>
                        <span class="gauge-arc-label excellent">Excellent</span>
                    </div>
                    <div class="score-gauge-value">
                        <div class="score-number" style="color: ${strokeColor}">${score}</div>
                        <div class="score-label">out of a possible</div>
                        <div class="score-max">${maxScore}</div>
                    </div>
                    <div class="score-gauge-labels">
                        <span>0</span>
                        <span>1000</span>
                    </div>
                </div>
            </div>
        `;
    },

    renderRecentChecks(checks) {
        const tbody = document.querySelector('#recentChecksTable tbody');
        if (!checks.length) {
            tbody.innerHTML = '<tr><td colspan="8" class="empty-state"><i class="fas fa-inbox"></i><h3>No health checks yet</h3><p>Run a health check to see results here</p></td></tr>';
            return;
        }

        tbody.innerHTML = checks.map(check => `
            <tr>
                <td><strong>${check.server_name || 'Unknown'}</strong><br><small class="text-light">${check.hostname || ''}</small></td>
                <td><span class="score-display score-${check.status}">${check.health_score || 0}</span></td>
                <td>${this.getStatusBadge(check.status)}</td>
                <td>
                    <div class="progress-bar" style="width: 100px; display: inline-block; vertical-align: middle; margin-right: 8px;">
                        <div class="progress-fill ${this.getProgressClass(check.cpu_percent)}" style="width: ${check.cpu_percent || 0}%"></div>
                    </div>
                    <span>${(check.cpu_percent || 0).toFixed(1)}%</span>
                </td>
                <td>
                    <div class="progress-bar" style="width: 100px; display: inline-block; vertical-align: middle; margin-right: 8px;">
                        <div class="progress-fill ${this.getProgressClass(check.memory_percent)}" style="width: ${check.memory_percent || 0}%"></div>
                    </div>
                    <span>${(check.memory_percent || 0).toFixed(1)}%</span>
                </td>
                <td>
                    <div class="progress-bar" style="width: 100px; display: inline-block; vertical-align: middle; margin-right: 8px;">
                        <div class="progress-fill ${this.getProgressClass(check.disk_percent)}" style="width: ${check.disk_percent || 0}%"></div>
                    </div>
                    <span>${(check.disk_percent || 0).toFixed(1)}%</span>
                </td>
                <td>${this.formatDate(check.executed_at)}</td>
                <td>
                    <button class="btn-icon" onclick="app.viewHealthCheckDetails(${check.id})" title="View Details">
                        <i class="fas fa-eye"></i>
                    </button>
                </td>
            </tr>
        `).join('');
    },

    renderServersTable() {
        const tbody = document.querySelector('#serversTable tbody');
        if (!this.servers.length) {
            tbody.innerHTML = '<tr><td colspan="7" class="empty-state"><i class="fas fa-server"></i><h3>No servers configured</h3><p>Add a server to get started</p></td></tr>';
            return;
        }

        tbody.innerHTML = this.servers.map(server => {
            const latestCheck = this.healthChecks.find(h => h.server_id === server.id);
            const score = latestCheck ? (latestCheck.health_score || 0) : '-';
            const scoreClass = latestCheck ? `score-${latestCheck.status}` : '';
            
            return `
            <tr>
                <td><strong>${server.name}</strong></td>
                <td>${server.hostname || '-'}</td>
                <td><code>${server.ip_address}</code></td>
                <td>${server.username || 'root'}</td>
                <td>${server.port || 22}</td>
                <td><span class="score-display ${scoreClass}">${score}</span></td>
                <td>
                    <button class="btn-icon" onclick="app.testServerConnection(${server.id})" title="Test Connection">
                        <i class="fas fa-plug"></i>
                    </button>
                    <button class="btn-icon" onclick="app.runHealthCheck(${server.id})" title="Run Health Check">
                        <i class="fas fa-heartbeat"></i>
                    </button>
                    <button class="btn-icon" onclick="app.deleteServer(${server.id})" title="Delete">
                        <i class="fas fa-trash"></i>
                    </button>
                </td>
            </tr>
        `}).join('');
    },

    renderHealthCheckServers() {
        const container = document.getElementById('healthCheckServers');
        if (!this.servers.length) {
            container.innerHTML = '<div class="empty-state"><i class="fas fa-server"></i><h3>No servers configured</h3><p>Add a server to run health checks</p></div>';
            return;
        }

        container.innerHTML = this.servers.map(server => {
            const latestCheck = this.healthChecks.find(h => h.server_id === server.id);
            const score = latestCheck ? (latestCheck.health_score || 0) : null;
            const scoreHtml = score !== null ? `<span class="score-display score-${latestCheck.status}">Score: ${score}</span>` : '';
            
            return `
            <div class="server-select-card">
                <div class="server-header">
                    <h4>${server.name}</h4>
                    <span class="badge badge-info">${server.ip_address}</span>
                </div>
                <p><i class="fas fa-user"></i> ${server.username || 'root'} | <i class="fas fa-network-wired"></i> Port ${server.port || 22}</p>
                <p><i class="fas fa-key"></i> ${server.ssh_key_path ? 'SSH Key' : 'Password'}</p>
                ${scoreHtml}
                <button class="btn btn-primary run-btn" onclick="app.runHealthCheck(${server.id})" id="runBtn-${server.id}">
                    <i class="fas fa-play"></i> Run Health Check
                </button>
            </div>
        `}).join('');
    },

    renderCommandsTable() {
        const tbody = document.querySelector('#commandsTable tbody');
        if (!this.commands.length) {
            tbody.innerHTML = '<tr><td colspan="7" class="empty-state"><i class="fas fa-terminal"></i><h3>No commands configured</h3><p>Add commands to run during health checks</p></td></tr>';
            return;
        }

        tbody.innerHTML = this.commands.map(cmd => `
            <tr>
                <td><strong>${cmd.name}</strong></td>
                <td><code class="cmd-code">${cmd.command}</code></td>
                <td><span class="badge badge-info">${cmd.category}</span></td>
                <td>${cmd.description || '-'}</td>
                <td>${cmd.requires_sudo ? '<i class="fas fa-check" style="color: var(--success)"></i>' : '<i class="fas fa-times" style="color: var(--text-light)"></i>'}</td>
                <td>
                    <label class="toggle-switch">
                        <input type="checkbox" ${cmd.enabled ? 'checked' : ''} onchange="app.toggleCommand(${cmd.id})">
                        <span class="toggle-slider"></span>
                    </label>
                </td>
                <td>
                    <button class="btn-icon" onclick="app.editCommand(${cmd.id})" title="Edit">
                        <i class="fas fa-edit"></i>
                    </button>
                    <button class="btn-icon" onclick="app.deleteCommand(${cmd.id})" title="Delete">
                        <i class="fas fa-trash"></i>
                    </button>
                </td>
            </tr>
        `).join('');
    },

    async loadHistory(serverId = '') {
        try {
            const endpoint = serverId ? `/api/servers/${serverId}/health-checks` : '/api/health-checks';
            const data = await this.api(endpoint);
            this.healthChecks = data.health_checks || [];
            this.renderHistoryTable();
        } catch (e) {
            console.error('Failed to load history:', e);
        }
    },

    renderHistoryTable() {
        const tbody = document.querySelector('#historyTable tbody');
        if (!this.healthChecks.length) {
            tbody.innerHTML = '<tr><td colspan="9" class="empty-state"><i class="fas fa-history"></i><h3>No health check history</h3><p>Run health checks to see history here</p></td></tr>';
            return;
        }

        tbody.innerHTML = this.healthChecks.map(check => `
            <tr>
                <td><strong>${check.server_name || 'Unknown'}</strong><br><small class="text-light">${check.hostname || ''}</small></td>
                <td><span class="score-display score-${check.status}">${check.health_score || 0}</span></td>
                <td>${this.getStatusBadge(check.status)}</td>
                <td>${check.summary || '-'}</td>
                <td>${(check.cpu_percent || 0).toFixed(1)}%</td>
                <td>${(check.memory_percent || 0).toFixed(1)}%</td>
                <td>${(check.disk_percent || 0).toFixed(1)}%</td>
                <td>${this.formatDate(check.executed_at)}</td>
                <td>
                    <button class="btn-icon" onclick="app.viewHealthCheckDetails(${check.id})" title="View Details">
                        <i class="fas fa-eye"></i>
                    </button>
                </td>
            </tr>
        `).join('');
    },

    updateHistoryFilter() {
        const select = document.getElementById('historyFilter');
        const currentVal = select.value;
        select.innerHTML = '<option value="">All Servers</option>' +
            this.servers.map(s => `<option value="${s.id}">${s.name}</option>`).join('');
        select.value = currentVal;
    },

    async addServer(form) {
        const formData = new FormData(form);
        const data = {
            name: formData.get('name'),
            hostname: formData.get('hostname'),
            ip_address: formData.get('ip_address'),
            port: parseInt(formData.get('port')) || 22,
            username: formData.get('username') || 'root',
            use_sudo: formData.get('use_sudo') === 'on',
            sudo_password: formData.get('sudo_password') || null,
            ssh_key_path: formData.get('ssh_key_path') || null
        };

        try {
            await this.api('/api/servers', {
                method: 'POST',
                body: JSON.stringify(data)
            });
            this.showToast('Server added successfully', 'success');
            this.closeModal('addServerModal');
            form.reset();
            await this.loadServers();
            if (this.currentView === 'servers') this.renderServersTable();
            if (this.currentView === 'dashboard') this.loadDashboard();
        } catch (e) {
            console.error('Failed to add server:', e);
        }
    },

    async saveCommand(form) {
        const formData = new FormData(form);
        const data = {
            name: formData.get('name'),
            command: formData.get('command'),
            description: formData.get('description') || null,
            category: formData.get('category') || 'system',
            enabled: formData.get('enabled') === 'on',
            requires_sudo: formData.get('requires_sudo') === 'on'
        };

        try {
            if (this.editingCommandId) {
                await this.api(`/api/commands/${this.editingCommandId}`, {
                    method: 'PUT',
                    body: JSON.stringify(data)
                });
                this.showToast('Command updated successfully', 'success');
            } else {
                await this.api('/api/commands', {
                    method: 'POST',
                    body: JSON.stringify(data)
                });
                this.showToast('Command added successfully', 'success');
            }
            this.closeModal('commandModal');
            form.reset();
            this.editingCommandId = null;
            await this.loadCommands();
        } catch (e) {
            console.error('Failed to save command:', e);
        }
    },

    async editCommand(commandId) {
        const cmd = this.commands.find(c => c.id === commandId);
        if (!cmd) return;

        this.editingCommandId = commandId;
        document.getElementById('commandModalTitle').textContent = 'Edit Command';
        document.getElementById('commandSubmitBtn').textContent = 'Update Command';
        document.getElementById('commandId').value = commandId;
        
        const form = document.getElementById('commandForm');
        form.querySelector('[name="name"]').value = cmd.name;
        form.querySelector('[name="command"]').value = cmd.command;
        form.querySelector('[name="description"]').value = cmd.description || '';
        form.querySelector('[name="category"]').value = cmd.category;
        form.querySelector('[name="requires_sudo"]').checked = cmd.requires_sudo;
        form.querySelector('[name="enabled"]').checked = cmd.enabled;

        this.openModal('commandModal');
    },

    async deleteCommand(commandId) {
        if (!confirm('Are you sure you want to delete this command?')) return;

        try {
            await this.api(`/api/commands/${commandId}`, { method: 'DELETE' });
            this.showToast('Command deleted successfully', 'success');
            await this.loadCommands();
        } catch (e) {
            console.error('Failed to delete command:', e);
        }
    },

    async toggleCommand(commandId) {
        try {
            await this.api(`/api/commands/${commandId}/toggle`, { method: 'POST' });
            this.showToast('Command toggled', 'success');
            await this.loadCommands();
        } catch (e) {
            console.error('Failed to toggle command:', e);
        }
    },

    async testConnection() {
        const form = document.getElementById('addServerForm');
        const formData = new FormData(form);
        const data = {
            ip_address: formData.get('ip_address'),
            port: parseInt(formData.get('port')) || 22,
            username: formData.get('username') || 'root',
            password: formData.get('sudo_password') || null,
            ssh_key_path: formData.get('ssh_key_path') || null,
            use_sudo: formData.get('use_sudo') === 'on',
            sudo_password: formData.get('sudo_password') || null
        };

        const btn = document.getElementById('testConnectionBtn');
        const originalText = btn.innerHTML;
        btn.innerHTML = '<span class="loading-spinner"></span> Testing...';
        btn.disabled = true;

        try {
            const result = await this.api('/api/test-ssh', {
                method: 'POST',
                body: JSON.stringify(data)
            });

            if (result.connected) {
                this.showToast(`Connection successful! ${result.system_info}`, 'success');
            } else {
                this.showToast(result.message, 'error');
            }
        } catch (e) {
            console.error('Test failed:', e);
        } finally {
            btn.innerHTML = originalText;
            btn.disabled = false;
        }
    },

    async testServerConnection(serverId) {
        this.showToast('Testing connection...', 'info');
        try {
            const result = await this.api(`/api/servers/${serverId}/test-connection`, { method: 'POST' });
            if (result.connected) {
                this.showToast('Connection successful!', 'success');
            } else {
                this.showToast(result.message, 'error');
            }
        } catch (e) {
            console.error('Test failed:', e);
        }
    },

    async runHealthCheck(serverId) {
        const btn = document.getElementById(`runBtn-${serverId}`);
        const originalText = btn ? btn.innerHTML : null;
        if (btn) {
            btn.innerHTML = '<span class="loading-spinner"></span> Running...';
            btn.disabled = true;
        }

        this.showToast('Running health check...', 'info');

        try {
            const result = await this.api(`/api/servers/${serverId}/health-check`, { method: 'POST' });

            if (result.success) {
                this.showToast(`Health check completed: Score ${result.health_score}`, 'success');
                this.showHealthCheckResult(result);
                if (this.currentView === 'dashboard') this.loadDashboard();
                if (this.currentView === 'servers') this.renderServersTable();
                if (this.currentView === 'health-checks') this.renderHealthCheckServers();
            } else {
                this.showToast(result.message, 'error');
            }
        } catch (e) {
            console.error('Health check failed:', e);
        } finally {
            if (btn) {
                btn.innerHTML = originalText;
                btn.disabled = false;
            }
        }
    },

    showHealthCheckResult(result) {
        const modal = document.getElementById('healthCheckResultModal');
        const body = document.getElementById('healthCheckResultBody');
        const data = result.data || {};
        const score = result.health_score || 0;

        let html = `
            <div class="result-section">
                <div style="display: flex; gap: 12px; align-items: center; margin-bottom: 20px; flex-wrap: wrap;">
                    <span class="badge badge-${result.status}">${result.status.toUpperCase()}</span>
                    <span style="color: var(--text-light); font-size: 0.875rem;">${result.summary}</span>
                </div>
                ${this.renderScoreGauge(score)}
            </div>
        `;

        // Memory
        if (data.memory) {
            html += `
                <div class="result-section">
                    <h4><i class="fas fa-memory"></i> Memory Usage</h4>
                    <div class="metric-grid">
                        <div class="metric-card">
                            <div class="metric-label">Total</div>
                            <div class="metric-value">${data.memory.total} MB</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">Used</div>
                            <div class="metric-value">${data.memory.used} MB</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">Free</div>
                            <div class="metric-value">${data.memory.free} MB</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">Usage</div>
                            <div class="metric-value">${data.memory.percent}%</div>
                            <div class="progress-bar" style="margin-top: 8px;">
                                <div class="progress-fill ${this.getProgressClass(data.memory.percent)}" style="width: ${data.memory.percent}%"></div>
                            </div>
                        </div>
                    </div>
                </div>
            `;
        }

        // Disk
        if (data.disk && data.disk.filesystems) {
            html += `
                <div class="result-section">
                    <h4><i class="fas fa-hdd"></i> Disk Usage</h4>
                    <div class="table-responsive">
                        <table class="data-table">
                            <thead><tr><th>Filesystem</th><th>Size</th><th>Used</th><th>Available</th><th>Usage</th><th>Mount</th></tr></thead>
                            <tbody>
                                ${data.disk.filesystems.map(fs => `
                                    <tr>
                                        <td>${fs.filesystem}</td>
                                        <td>${fs.size}</td>
                                        <td>${fs.used}</td>
                                        <td>${fs.available}</td>
                                        <td>
                                            <div class="progress-bar" style="width: 80px; display: inline-block; vertical-align: middle; margin-right: 8px;">
                                                <div class="progress-fill ${this.getProgressClass(fs.percent)}" style="width: ${fs.percent}%"></div>
                                            </div>
                                            ${fs.percent}%
                                        </td>
                                        <td><code>${fs.mount}</code></td>
                                    </tr>
                                `).join('')}
                            </tbody>
                        </table>
                    </div>
                </div>
            `;
        }

        // CPU & Load
        if (data.loadavg) {
            html += `
                <div class="result-section">
                    <h4><i class="fas fa-microchip"></i> CPU & Load Average</h4>
                    <div class="metric-grid">
                        <div class="metric-card">
                            <div class="metric-label">Load (1m)</div>
                            <div class="metric-value">${data.loadavg.load_1m}</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">Load (5m)</div>
                            <div class="metric-value">${data.loadavg.load_5m}</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">Load (15m)</div>
                            <div class="metric-value">${data.loadavg.load_15m}</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">CPU Usage</div>
                            <div class="metric-value">${result.cpu_percent?.toFixed(1) || 0}%</div>
                            <div class="progress-bar" style="margin-top: 8px;">
                                <div class="progress-fill ${this.getProgressClass(result.cpu_percent)}" style="width: ${result.cpu_percent || 0}%"></div>
                            </div>
                        </div>
                    </div>
                </div>
            `;
        }

        // VMStat
        if (data.vmstat) {
            html += `
                <div class="result-section">
                    <h4><i class="fas fa-chart-bar"></i> VM Statistics</h4>
                    <div class="metric-grid">
                        <div class="metric-card">
                            <div class="metric-label">Runnable Processes</div>
                            <div class="metric-value">${data.vmstat.r}</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">Blocked Processes</div>
                            <div class="metric-value">${data.vmstat.b}</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">User CPU %</div>
                            <div class="metric-value">${data.vmstat.us}%</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">System CPU %</div>
                            <div class="metric-value">${data.vmstat.sy}%</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">Idle CPU %</div>
                            <div class="metric-value">${data.vmstat.id}%</div>
                        </div>
                        <div class="metric-card">
                            <div class="metric-label">Wait IO %</div>
                            <div class="metric-value">${data.vmstat.wa}%</div>
                        </div>
                    </div>
                </div>
            `;
        }

        // Top Processes
        if (data.top_processes && data.top_processes.length) {
            html += `
                <div class="result-section">
                    <h4><i class="fas fa-tasks"></i> Top Processes by CPU</h4>
                    <div class="table-responsive">
                        <table class="data-table process-table">
                            <thead><tr><th>PID</th><th>User</th><th>CPU%</th><th>MEM%</th><th>Command</th></tr></thead>
                            <tbody>
                                ${data.top_processes.slice(0, 10).map(p => `
                                    <tr>
                                        <td><code>${p.pid}</code></td>
                                        <td>${p.user}</td>
                                        <td><span class="badge badge-${p.cpu > 50 ? 'critical' : p.cpu > 20 ? 'warning' : 'healthy'}">${p.cpu}%</span></td>
                                        <td>${p.mem}%</td>
                                        <td style="max-width: 300px; overflow: hidden; text-overflow: ellipsis;">${p.command}</td>
                                    </tr>
                                `).join('')}
                            </tbody>
                        </table>
                    </div>
                </div>
            `;
        }

        // Uptime
        if (data.uptime) {
            html += `
                <div class="result-section">
                    <h4><i class="fas fa-clock"></i> Uptime</h4>
                    <div class="pre-output">${data.uptime.uptime}</div>
                </div>
            `;
        }

        body.innerHTML = html;
        this.openModal('healthCheckResultModal');
    },

    async viewHealthCheckDetails(checkId) {
        try {
            const data = await this.api(`/api/health-checks/${checkId}/details`);
            const modal = document.getElementById('healthCheckResultModal');
            const body = document.getElementById('healthCheckResultBody');

            let html = '<div class="result-section"><h4>Command Outputs</h4>';
            data.details.forEach(detail => {
                html += `
                    <div style="margin-bottom: 20px;">
                        <h5 style="font-size: 0.8rem; color: var(--primary); margin-bottom: 8px; text-transform: uppercase;">${detail.command_name}</h5>
                        <div class="pre-output">${detail.command_output || 'No output'}</div>
                    </div>
                `;
            });
            html += '</div>';

            body.innerHTML = html;
            this.openModal('healthCheckResultModal');
        } catch (e) {
            console.error('Failed to load details:', e);
        }
    },

    async deleteServer(serverId) {
        if (!confirm('Are you sure you want to delete this server?')) return;

        try {
            await this.api(`/api/servers/${serverId}`, { method: 'DELETE' });
            this.showToast('Server deleted successfully', 'success');
            await this.loadServers();
            if (this.currentView === 'dashboard') this.loadDashboard();
        } catch (e) {
            console.error('Failed to delete server:', e);
        }
    },

    filterServers(query) {
        const rows = document.querySelectorAll('#serversTable tbody tr');
        const lowerQuery = query.toLowerCase();
        rows.forEach(row => {
            const text = row.textContent.toLowerCase();
            row.style.display = text.includes(lowerQuery) ? '' : 'none';
        });
    },

    getStatusBadge(status) {
        const classes = {
            excellent: 'badge-excellent',
            good: 'badge-good',
            fair: 'badge-fair',
            poor: 'badge-poor',
            critical: 'badge-critical',
            healthy: 'badge-excellent',
            warning: 'badge-fair'
        };
        const icons = {
            excellent: 'fa-trophy',
            good: 'fa-check-circle',
            fair: 'fa-exclamation-circle',
            poor: 'fa-exclamation-triangle',
            critical: 'fa-times-circle',
            healthy: 'fa-check-circle',
            warning: 'fa-exclamation-triangle'
        };
        return `<span class="badge ${classes[status] || 'badge-info'}"><i class="fas ${icons[status] || 'fa-info-circle'}"></i> ${status || 'Unknown'}</span>`;
    },

    getProgressClass(value) {
        if (value >= 85) return 'high';
        if (value >= 60) return 'medium';
        return 'low';
    },

    formatDate(dateStr) {
        if (!dateStr) return '-';
        const date = new Date(dateStr);
        return date.toLocaleString();
    },

    openModal(id) {
        document.getElementById(id).classList.add('active');
    },

    closeModal(id) {
        document.getElementById(id).classList.remove('active');
    },

    showToast(message, type = 'info') {
        const container = document.getElementById('toastContainer');
        const toast = document.createElement('div');
        toast.className = `toast ${type}`;

        const icons = {
            success: 'fa-check-circle',
            error: 'fa-times-circle',
            warning: 'fa-exclamation-triangle',
            info: 'fa-info-circle'
        };

        toast.innerHTML = `
            <i class="fas ${icons[type]}"></i>
            <span>${message}</span>
        `;

        container.appendChild(toast);
        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transform = 'translateX(100%)';
            setTimeout(() => toast.remove(), 300);
        }, 5000);
    }
};

// Initialize app when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    app.init();
});
