/** @odoo-module **/

export const MOM_POLISH_FIELDS = ["key_discussion", "decisions", "action_items"];

export function getMOMContextInfo(component) {
    let taskNames = [];
    if (typeof component.getSelectedModalTasksList === "function") {
        taskNames = (component.getSelectedModalTasksList() || [])
            .map((t) => t.name)
            .filter(Boolean);
    }
    if (!taskNames.length) {
        const taskId = parseInt(component.state.newMOM.task_id, 10);
        const matchedTask = (component.state.tasksSimple || []).find((t) => t.id === taskId);
        if (matchedTask && matchedTask.name) {
            taskNames.push(matchedTask.name);
        } else if (component.state.newMOM.task_name) {
            taskNames.push(component.state.newMOM.task_name);
        }
    }
    return {
        meeting_subject: component.state.newMOM.name || "",
        task_name: taskNames.join(", "),
    };
}

export function applyPolishedFields(newMOM, undoHistory, polishedMap) {
    let updatedCount = 0;
    for (const [fieldName, polishedText] of Object.entries(polishedMap || {})) {
        if (typeof polishedText === "string" && polishedText.trim()) {
            undoHistory[fieldName] = newMOM[fieldName] || "";
            newMOM[fieldName] = polishedText;
            updatedCount += 1;
        }
    }
    return updatedCount;
}

export function applySmartFillResult(newMOM, undoHistory, data) {
    let filledCount = 0;
    if (data.name && !(newMOM.name || "").trim()) {
        newMOM.name = data.name;
        filledCount += 1;
    }

    for (const fieldName of MOM_POLISH_FIELDS) {
        if (data[fieldName]) {
            undoHistory[fieldName] = newMOM[fieldName] || "";
            newMOM[fieldName] = data[fieldName];
            filledCount += 1;
        }
    }

    if (Array.isArray(data.attendee_ids) && data.attendee_ids.length > 0) {
        const currentIds = new Set(newMOM.attendee_ids || []);
        let addedAttendees = 0;
        for (const uid of data.attendee_ids) {
            if (!currentIds.has(uid)) {
                newMOM.attendee_ids.push(uid);
                currentIds.add(uid);
                addedAttendees += 1;
            }
        }
        if (addedAttendees > 0) {
            filledCount += 1;
        }
    }
    return filledCount;
}
