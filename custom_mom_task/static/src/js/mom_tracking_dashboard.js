/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

export class MOMTrackingDashboard extends Component {
    static template = "custom_mom_task.MOMTrackingDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.dialog = useService("dialog");

        this.state = useState({
            loading: true,
            activeTileTab: "all", // "all", "mom", "blockers", "timeline"
            metrics: {
                total_moms: 0,
                active_blockers: 0,
                critical_blockers: 0,
                tracked_tasks: 0,
                overdue_timelines: 0,
            },
            moms: [],
            blockers: [],
            timelines: [],
            departments: [],
            projects: [],
            users: [],
            currentUserId: null,
            tasksSimple: [],
            filters: {
                department_id: "all",
                project_id: "all",
                blocker_status: "all",
                search_term: "",
            },
            expandedMOMs: {},
            attendeeSearch: "",
            modalTaskProjectId: "all",
            modalTaskSearch: "",
            modalTasks: [],
            modalTasksLoading: false,
            showTaskDropdown: false,
            selectedModalTaskCache: null,
            selectedModalTasksMap: {},
            showQuickCreateTask: false,
            quickCreateTaskSaving: false,
            quickNewTask: {
                name: "",
                project_id: "",
                department_id: "",
                date_deadline: "",
                user_id: "",
            },
            // New / Edit MOM modal state
            showNewMOMModal: false,
            editingMOMId: null,
            newMOM: {
                name: "",
                task_id: null,
                task_ids: [],
                task_name: "",
                date: "",
                attendee_ids: [],
                key_discussion: "",
                decisions: "",
                action_items: "",
            },
            // New Blocker modal state
            showNewBlockerModal: false,
            newBlocker: {
                name: "",
                task_id: null,
                category: "internal",
                severity: "critical",
                assigned_to: null,
            },
            // Resolve Blocker modal state
            showResolveBlockerModal: false,
            resolveBlockerId: null,
            resolveNotes: "",
        });

        onWillStart(async () => {
            await this.loadData();
        });
    }

    async loadData() {
        this.state.loading = true;
        try {
            const res = await this.orm.call("project.task", "get_task_tracking_dashboard_data", [], {
                filters: this.state.filters,
            });

            this.state.metrics = res.metrics || this.state.metrics;
            this.state.moms = res.moms || [];
            this.state.blockers = res.blockers || [];
            this.state.timelines = res.timelines || [];
            this.state.departments = res.departments || [];
            this.state.projects = res.projects || [];
            this.state.users = res.users || [];
            this.state.currentUserId = res.current_user_id || null;
            this.state.tasksSimple = res.tasks_simple || [];
        } catch (err) {
            console.error("Error loading MOM tracking dashboard data:", err);
            this.notification.add("Failed to load MOM tracking data.", { type: "danger" });
        } finally {
            this.state.loading = false;
        }
    }

    switchTileTab(tab) {
        this.state.activeTileTab = tab;
    }

    // Filter Handlers
    async onDepartmentChange(e) {
        this.state.filters.department_id = e.target.value;
        await this.loadData();
    }

    async onProjectChange(e) {
        this.state.filters.project_id = e.target.value;
        await this.loadData();
    }

    async onBlockerStatusChange(status) {
        this.state.filters.blocker_status = status;
        await this.loadData();
    }

    async onSearchInput(e) {
        this.state.filters.search_term = e.target.value;
        clearTimeout(this._searchTimeout);
        this._searchTimeout = setTimeout(async () => {
            await this.loadData();
        }, 350);
    }

    // Open Task in Custom Task Detail or Standard Form
    openTask(taskId) {
        if (!taskId) return;
        this.action.doAction({
            type: "ir.actions.client",
            tag: "custom_task_detail.task_detail_view",
            name: `Task #${taskId}`,
            context: { active_id: taskId, task_id: taskId },
            params: { task_id: taskId },
        });
    }

    toggleMOM(momId) {
        this.state.expandedMOMs[momId] = !this.state.expandedMOMs[momId];
    }

    async deleteMOM(momId) {
        if (!momId) return;
        this.dialog.add(ConfirmationDialog, {
            title: "Delete Minutes of Meeting",
            body: "Are you sure you want to delete this Minutes of Meeting record? This action cannot be undone.",
            confirmLabel: "Delete",
            confirm: async () => {
                try {
                    await this.orm.call("project.task", "delete_task_mom", [momId]);
                    this.notification.add("Minutes of Meeting deleted successfully.", { type: "success" });
                    await this.loadData();
                } catch (err) {
                    console.error("Error deleting MOM:", err);
                    this.notification.add("Could not delete Minutes of Meeting.", { type: "danger" });
                }
            },
            cancel: () => { },
        });
    }

    async deleteBlocker(blockerId) {
        if (!blockerId) return;
        this.dialog.add(ConfirmationDialog, {
            title: "Delete Blocker",
            body: "Are you sure you want to delete this blocker record? This action cannot be undone.",
            confirmLabel: "Delete",
            confirm: async () => {
                try {
                    await this.orm.call("project.task", "delete_task_blocker", [blockerId]);
                    this.notification.add("Blocker deleted successfully.", { type: "success" });
                    await this.loadData();
                } catch (err) {
                    console.error("Error deleting blocker:", err);
                    this.notification.add("Could not delete blocker.", { type: "danger" });
                }
            },
            cancel: () => { },
        });
    }

    // ═══ Modal Handlers: New & Edit MOM ═══
    _getNowLocalInputValue() {
        const d = new Date();
        const pad = (n) => String(n).padStart(2, "0");
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }

    _cacheModalTasks(tasks) {
        for (const t of tasks || []) {
            if (t && t.id) {
                this.state.selectedModalTasksMap[t.id] = t;
            }
        }
    }

    _initModalTaskSelection(targetKey, preselected = null, preserveAllProjects = false) {
        clearTimeout(this._modalTaskSearchTimeout);
        const initialProjectId = preserveAllProjects ? "all" : (this.state.filters.project_id || "all");
        this.state.modalTaskProjectId = initialProjectId;
        this.state.modalTaskSearch = "";
        this.state.modalTasks = [...(this.state.tasksSimple || [])];
        this.state.modalTasksLoading = false;
        this.state.showTaskDropdown = false;
        this.state.showQuickCreateTask = false;
        this.state.quickCreateTaskSaving = false;
        this.state.selectedModalTaskCache = null;
        this.state.selectedModalTasksMap = {};
        this._cacheModalTasks(this.state.modalTasks);

        if (preserveAllProjects && this.state.filters.project_id && this.state.filters.project_id !== "all") {
            this._fetchModalTasks(targetKey, true);
        }

        if (targetKey === "newMOM") {
            if (Array.isArray(preselected)) {
                this._cacheModalTasks(preselected);
                return preselected.map(t => t.id).filter(Boolean);
            }
            if (preselected) {
                const pid = parseInt(preselected);
                const match = this.state.modalTasks.find(t => t.id === pid);
                if (match) {
                    this.state.selectedModalTasksMap[pid] = match;
                }
                return pid ? [pid] : [];
            }
            return [];
        }

        if (preselected) {
            const match = this.state.modalTasks.find(t => t.id === parseInt(preselected));
            if (match) {
                this.state.selectedModalTaskCache = match;
            }
            return preselected;
        }
        const firstGroupTask = this.getGroupedModalTasks()[0]?.tasks[0] || this.state.modalTasks[0] || null;
        if (firstGroupTask) {
            this.state.selectedModalTaskCache = firstGroupTask;
            return firstGroupTask.id;
        }
        return null;
    }

    openNewMOMModal(preselectedTaskId = null) {
        this.state.attendeeSearch = "";
        this.state.editingMOMId = null;
        const selectedTaskIds = this._initModalTaskSelection("newMOM", preselectedTaskId, false);
        this.state.newMOM = {
            name: "",
            task_id: selectedTaskIds[0] || null,
            task_ids: selectedTaskIds,
            task_name: "",
            date: this._getNowLocalInputValue(),
            attendee_ids: [],
            key_discussion: "",
            decisions: "",
            action_items: "",
        };
        this.state.showNewMOMModal = true;
    }

    openEditMOMModal(mom) {
        if (!mom) return;
        this.state.attendeeSearch = "";
        this.state.editingMOMId = mom.id;
        const preselectedTasks = (mom.tasks && mom.tasks.length)
            ? mom.tasks
            : (mom.task_id ? [{ id: mom.task_id, name: `#${mom.task_id} - ${mom.task_name || "Task"}`, title: mom.task_name || "Task", project_name: mom.project_name || "" }] : []);
        const selectedTaskIds = this._initModalTaskSelection("newMOM", preselectedTasks, true);
        this.state.newMOM = {
            name: mom.name || "",
            task_id: selectedTaskIds[0] || null,
            task_ids: selectedTaskIds,
            task_name: mom.task_name || "",
            date: mom.date_iso || this._getNowLocalInputValue(),
            attendee_ids: (mom.attendees || []).map(a => a.id),
            key_discussion: mom.key_discussion || "",
            decisions: mom.decisions || "",
            action_items: mom.action_items || "",
        };
        this.state.showNewMOMModal = true;
    }

    closeNewMOMModal() {
        clearTimeout(this._modalTaskSearchTimeout);
        this.state.showNewMOMModal = false;
        this.state.editingMOMId = null;
        this.state.attendeeSearch = "";
        this.state.modalTaskSearch = "";
        this.state.showTaskDropdown = false;
        this.state.showQuickCreateTask = false;
    }

        hasModalTaskInList(targetKey = "newMOM") {
            const tid = parseInt(this.state[targetKey]?.task_id);
            if (!tid) return true;
            return this.getFilteredModalTasks().some(t => t.id === tid);
        }

        hasMOMTaskInList() {
            return this.hasModalTaskInList("newMOM");
        }

        getFilteredModalTasks() {
            let tasks = this.state.modalTasks || [];
            const projId = this.state.modalTaskProjectId;
            if (projId && projId !== "all") {
                if (projId === "none") {
                    tasks = tasks.filter(t => !t.project_id);
                } else {
                    const pid = parseInt(projId);
                    tasks = tasks.filter(t => t.project_id === pid);
                }
            }
            const q = (this.state.modalTaskSearch || "").trim().toLowerCase();
            if (q) {
                const cleanQ = q.startsWith("#") ? q.slice(1).trim() : q;
                tasks = tasks.filter(t =>
                    (t.name || "").toLowerCase().includes(q) ||
                    (t.project_name || "").toLowerCase().includes(q) ||
                    (cleanQ && String(t.id) === cleanQ)
                );
            }
            return tasks;
        }

        getGroupedModalTasks() {
            const tasks = this.getFilteredModalTasks();
            const groupsMap = new Map();
            for (const t of tasks) {
                const key = t.project_id || "none";
                const label = t.project_name || "No Project";
                if (!groupsMap.has(key)) {
                    groupsMap.set(key, {
                        key: String(key),
                        project_name: label,
                        tasks: [],
                    });
                }
                groupsMap.get(key).tasks.push(t);
            }
            return Array.from(groupsMap.values()).sort((a, b) => {
                if (a.key === "none") return 1;
                if (b.key === "none") return -1;
                return a.project_name.localeCompare(b.project_name);
            });
        }

        _syncSelectedModalTask(targetKey) {
            const filtered = this.getFilteredModalTasks();
            this._cacheModalTasks(filtered);
            if (targetKey === "newMOM") {
                // Keep all selected task_ids intact across project/search filter changes
                return;
            }
            const currentId = parseInt(this.state[targetKey]?.task_id);
            if (filtered.length > 0) {
                const existing = filtered.find(t => t.id === currentId);
                if (existing) {
                    this.state.selectedModalTaskCache = existing;
                } else {
                    const first = this.getGroupedModalTasks()[0]?.tasks[0] || filtered[0];
                    this.state[targetKey].task_id = first.id;
                    this.state.selectedModalTaskCache = first;
                }
            } else {
                this.state[targetKey].task_id = null;
                this.state.selectedModalTaskCache = null;
            }
        }

    async _fetchModalTasks(targetKey, keepCurrentSelection = false) {
            const seq = (this._modalTaskFetchSeq || 0) + 1;
            this._modalTaskFetchSeq = seq;
            this.state.modalTasksLoading = true;
            try {
                const res = await this.orm.call("project.task", "search_modal_tasks", [], {
                    project_id: this.state.modalTaskProjectId,
                    search_term: this.state.modalTaskSearch,
                    limit: 300,
                });
                if (seq !== this._modalTaskFetchSeq) return;
                this.state.modalTasks = res || [];
                this._cacheModalTasks(this.state.modalTasks);
                if (targetKey !== "newMOM" && (!keepCurrentSelection || !this.state[targetKey]?.task_id)) {
                    this._syncSelectedModalTask(targetKey);
                }
            } catch (err) {
                if (seq === this._modalTaskFetchSeq) {
                    console.error("Error searching modal tasks:", err);
                }
            } finally {
                if (seq === this._modalTaskFetchSeq) {
                    this.state.modalTasksLoading = false;
                }
            }
        }

        _getActiveModalTaskKey() {
            return this.state.showNewBlockerModal ? "newBlocker" : "newMOM";
        }

        isMultiTaskModal() {
            return !this.state.showNewBlockerModal;
        }

        getActiveModalTaskId() {
            const key = this._getActiveModalTaskKey();
            return this.state[key]?.task_id || null;
        }

        isModalProjectSelected(projId) {
            return String(this.state.modalTaskProjectId) === String(projId);
        }

        isModalTaskSelected(taskId) {
            if (this.isMultiTaskModal()) {
                return (this.state.newMOM.task_ids || []).includes(taskId);
            }
            return parseInt(this.getActiveModalTaskId()) === taskId;
        }

        shouldShowFallbackMOMTask() {
            return Boolean(
                this.state.showNewMOMModal &&
                this.state.editingMOMId &&
                !this.state.modalTaskSearch &&
                this.state.modalTaskProjectId === "all" &&
                !this.hasModalTaskInList("newMOM")
            );
        }

        onModalTaskProjectChange(e) {
            const targetKey = this._getActiveModalTaskKey();
            this.state.modalTaskProjectId = e.target.value;
            this.state.showTaskDropdown = true;
            this._syncSelectedModalTask(targetKey);
            clearTimeout(this._modalTaskSearchTimeout);
            this._fetchModalTasks(targetKey);
        }

        onModalTaskSearchInput(e) {
            const targetKey = this._getActiveModalTaskKey();
            this.state.modalTaskSearch = e.target.value;
            this.state.showTaskDropdown = true;
            this._syncSelectedModalTask(targetKey);
            clearTimeout(this._modalTaskSearchTimeout);
            this._modalTaskSearchTimeout = setTimeout(() => {
                this._fetchModalTasks(targetKey);
            }, 250);
        }

        clearModalTaskSearch() {
            const targetKey = this._getActiveModalTaskKey();
            this.state.modalTaskSearch = "";
            this._syncSelectedModalTask(targetKey);
            clearTimeout(this._modalTaskSearchTimeout);
            this._fetchModalTasks(targetKey);
        }

        toggleTaskDropdown() {
            this.state.showTaskDropdown = !this.state.showTaskDropdown;
        }

        closeTaskDropdown() {
            this.state.showTaskDropdown = false;
        }

        selectModalTask(task) {
            if (!task) return;
            this.state.selectedModalTasksMap[task.id] = task;
            if (this.isMultiTaskModal()) {
                const list = this.state.newMOM.task_ids || [];
                const idx = list.indexOf(task.id);
                if (idx > -1) {
                    list.splice(idx, 1);
                } else {
                    list.push(task.id);
                }
                this.state.newMOM.task_ids = [...list];
                this.state.newMOM.task_id = this.state.newMOM.task_ids[0] || null;
                return;
            }
            const targetKey = this._getActiveModalTaskKey();
            this.state[targetKey].task_id = task.id;
            this.state.selectedModalTaskCache = task;
            this.state.showTaskDropdown = false;
        }

        removeSelectedModalTask(taskId) {
            if (!this.isMultiTaskModal()) return;
            this.state.newMOM.task_ids = (this.state.newMOM.task_ids || []).filter(id => id !== taskId);
            this.state.newMOM.task_id = this.state.newMOM.task_ids[0] || null;
        }

        clearSelectedModalTasks() {
            if (!this.isMultiTaskModal()) return;
            this.state.newMOM.task_ids = [];
            this.state.newMOM.task_id = null;
        }

        getSelectedModalTasksList() {
            const ids = this.state.newMOM.task_ids || [];
            return ids.map(id => {
                return (
                    this.state.selectedModalTasksMap[id] ||
                    (this.state.modalTasks || []).find(t => t.id === id) ||
                    { id, name: `#${id}`, title: `Task #${id}`, project_name: "" }
                );
            });
        }

        _getDefaultDeadlineInputValue() {
            const d = new Date();
            d.setDate(d.getDate() + 3);
            const pad = (n) => String(n).padStart(2, "0");
            return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
        }

        toggleQuickCreateTask() {
            if (this.state.showQuickCreateTask) {
                this.state.showQuickCreateTask = false;
                return;
            }
            this.state.showTaskDropdown = false;
            const projId = (this.state.modalTaskProjectId && this.state.modalTaskProjectId !== "all" && this.state.modalTaskProjectId !== "none")
                ? this.state.modalTaskProjectId
                : (this.state.projects[0]?.id || "");
            const projObj = (this.state.projects || []).find(p => String(p.id) === String(projId));
            const deptId = projObj?.department_id
                || (this.state.filters.department_id !== "all" ? this.state.filters.department_id : "")
                || (this.state.departments[0]?.id || "");
            this.state.quickNewTask = {
                name: (this.state.modalTaskSearch || "").trim(),
                project_id: projId ? String(projId) : "",
                department_id: deptId ? String(deptId) : "",
                date_deadline: this._getDefaultDeadlineInputValue(),
                user_id: this.state.currentUserId ? String(this.state.currentUserId) : "",
            };
            this.state.showQuickCreateTask = true;
        }

        closeQuickCreateTask() {
            this.state.showQuickCreateTask = false;
        }

        onQuickTaskProjectChange(e) {
            const val = e.target.value;
            this.state.quickNewTask.project_id = val;
            const projObj = (this.state.projects || []).find(p => String(p.id) === String(val));
            if (projObj && projObj.department_id) {
                this.state.quickNewTask.department_id = String(projObj.department_id);
            }
        }

        isQuickTaskProjectSelected(projId) {
            return String(this.state.quickNewTask.project_id) === String(projId);
        }

        async saveQuickCreateTask() {
            const title = (this.state.quickNewTask.name || "").trim();
            if (!title) {
                this.notification.add("Please enter a task title.", { type: "warning" });
                return;
            }
            if (this.state.quickCreateTaskSaving) return;
            this.state.quickCreateTaskSaving = true;
            try {
                const payload = {
                    name: title,
                    project_id: this.state.quickNewTask.project_id ? parseInt(this.state.quickNewTask.project_id) : false,
                    department_id: this.state.quickNewTask.department_id ? parseInt(this.state.quickNewTask.department_id) : false,
                    date_deadline: this.state.quickNewTask.date_deadline || false,
                    user_id: this.state.quickNewTask.user_id ? parseInt(this.state.quickNewTask.user_id) : false,
                };
                const created = await this.orm.call("project.task", "quick_create_modal_task", [payload]);
                if (created && created.id) {
                    this.state.selectedModalTasksMap[created.id] = created;
                    this.state.modalTasks = [created, ...(this.state.modalTasks || []).filter(t => t.id !== created.id)];
                    this.state.tasksSimple = [created, ...(this.state.tasksSimple || []).filter(t => t.id !== created.id)];
                    if (this.isMultiTaskModal()) {
                        const list = this.state.newMOM.task_ids || [];
                        if (!list.includes(created.id)) {
                            this.state.newMOM.task_ids = [...list, created.id];
                        }
                        this.state.newMOM.task_id = this.state.newMOM.task_ids[0] || created.id;
                    } else {
                        this.state.newBlocker.task_id = created.id;
                        this.state.selectedModalTaskCache = created;
                    }
                    this.state.modalTaskSearch = "";
                    this.state.showQuickCreateTask = false;
                    this.notification.add(`Task #${created.id} created and linked!`, { type: "success" });
                }
            } catch (err) {
                console.error("Error creating quick task:", err);
                this.notification.add("Could not create task. Check project/department permissions.", { type: "danger" });
            } finally {
                this.state.quickCreateTaskSaving = false;
            }
        }

        getSelectedModalTaskDisplay() {
            const tid = parseInt(this.getActiveModalTaskId());
            if (!tid) return null;
            const found = (this.state.modalTasks || []).find(t => t.id === tid);
            if (found) return found;
            if (this.state.selectedModalTaskCache && this.state.selectedModalTaskCache.id === tid) {
                return this.state.selectedModalTaskCache;
            }
            if (this.state.showNewMOMModal && this.state.editingMOMId && this.state.newMOM.task_id === tid) {
                return {
                    id: tid,
                    name: `#${tid} - ${this.state.newMOM.task_name || "Task"}`,
                    title: this.state.newMOM.task_name || "Task",
                    project_name: "",
                };
            }
            return { id: tid, name: `#${tid}`, title: `Task #${tid}`, project_name: "" };
        }

        getTaskDisplayTitle(task) {
            if (!task) return "";
            if (task.title) return task.title;
            const prefix = `#${task.id} - `;
            if ((task.name || "").startsWith(prefix)) {
                return task.name.slice(prefix.length);
            }
            return task.name || "";
        }

        clearAttendeeSearch() {
            this.state.attendeeSearch = "";
        }

        getFilteredAttendees() {
            const users = this.state.users || [];
            const q = (this.state.attendeeSearch || "").trim().toLowerCase();
            if (!q) {
                return users;
            }
            return users.filter(u => (u.name || "").toLowerCase().includes(q));
        }

        toggleMOMAttendee(userId) {
            const idx = this.state.newMOM.attendee_ids.indexOf(userId);
            if (idx > -1) {
                this.state.newMOM.attendee_ids.splice(idx, 1);
            } else {
                this.state.newMOM.attendee_ids.push(userId);
            }
        }

    async saveNewMOM() {
            const taskIds = (this.state.newMOM.task_ids || []).map(id => parseInt(id)).filter(Boolean);
            if (!this.state.newMOM.name || taskIds.length === 0) {
                this.notification.add("Please specify meeting subject and select at least one task.", { type: "warning" });
                return;
            }

            try {
                const vals = {
                    name: this.state.newMOM.name,
                    task_id: taskIds[0],
                    task_ids: [[6, 0, taskIds]],
                    date: this.state.newMOM.date || false,
                    attendee_ids: [[6, 0, this.state.newMOM.attendee_ids]],
                    key_discussion: this.state.newMOM.key_discussion,
                    decisions: this.state.newMOM.decisions,
                    action_items: this.state.newMOM.action_items,
                };

                if (this.state.editingMOMId) {
                    await this.orm.call("project.task", "update_task_mom", [this.state.editingMOMId, vals]);
                    this.notification.add("Minutes of Meeting updated successfully!", { type: "success" });
                } else {
                    await this.orm.call("project.task", "create_task_mom", [vals]);
                    this.notification.add("Minutes of Meeting saved successfully!", { type: "success" });
                }
                this.closeNewMOMModal();
                await this.loadData();
            } catch (err) {
                console.error("Error saving MOM:", err);
                this.notification.add("Could not save MOM.", { type: "danger" });
            }
        }

        // ═══ Modal Handlers: New Blocker ═══
        openNewBlockerModal(preselectedTaskId = null) {
            const selectedTaskId = this._initModalTaskSelection("newBlocker", preselectedTaskId, false);
            this.state.newBlocker = {
                name: "",
                task_id: selectedTaskId,
                category: "internal",
                severity: "critical",
                assigned_to: null,
            };
            this.state.showNewBlockerModal = true;
        }

        closeNewBlockerModal() {
            clearTimeout(this._modalTaskSearchTimeout);
            this.state.showNewBlockerModal = false;
            this.state.modalTaskSearch = "";
            this.state.showTaskDropdown = false;
            this.state.showQuickCreateTask = false;
        }

    async saveNewBlocker() {
            if (!this.state.newBlocker.name || !this.state.newBlocker.task_id) {
                this.notification.add("Please specify blocker description and select a task.", { type: "warning" });
                return;
            }

            try {
                const vals = {
                    name: this.state.newBlocker.name,
                    task_id: parseInt(this.state.newBlocker.task_id),
                    category: this.state.newBlocker.category,
                    severity: this.state.newBlocker.severity,
                    assigned_to: this.state.newBlocker.assigned_to ? parseInt(this.state.newBlocker.assigned_to) : false,
                    status: "active",
                };

                await this.orm.call("project.task", "create_task_blocker", [vals]);
                this.notification.add("Blocker reported successfully!", { type: "success" });
                this.closeNewBlockerModal();
                await this.loadData();
            } catch (err) {
                console.error("Error reporting blocker:", err);
                this.notification.add("Could not report blocker.", { type: "danger" });
            }
        }

        // ═══ Modal Handlers: Resolve Blocker ═══
        openResolveBlockerModal(blockerId) {
            this.state.resolveBlockerId = blockerId;
            this.state.resolveNotes = "";
            this.state.showResolveBlockerModal = true;
        }

        closeResolveBlockerModal() {
            this.state.showResolveBlockerModal = false;
            this.state.resolveBlockerId = null;
            this.state.resolveNotes = "";
        }

    async confirmResolveBlocker() {
            if (!this.state.resolveBlockerId) return;

            try {
                await this.orm.call("project.task", "resolve_task_blocker", [
                    this.state.resolveBlockerId,
                    this.state.resolveNotes,
                ]);
                this.notification.add("Blocker marked as resolved!", { type: "success" });
                this.closeResolveBlockerModal();
                await this.loadData();
            } catch (err) {
                console.error("Error resolving blocker:", err);
                this.notification.add("Could not resolve blocker.", { type: "danger" });
            }
        }

        // Helpers
        getFilteredBlockers() {
            if (this.state.filters.blocker_status === "active") {
                return this.state.blockers.filter(b => b.status === "active");
            }
            if (this.state.filters.blocker_status === "resolved") {
                return this.state.blockers.filter(b => b.status === "resolved");
            }
            return this.state.blockers;
        }
    }

// Register action in Odoo Registry
registry.category("actions").add("custom_mom_task.mom_dashboard", MOMTrackingDashboard);
// Alias for backwards compatibility if needed
registry.category("actions").add("custom_mytask.task_tracking_dashboard", MOMTrackingDashboard);
