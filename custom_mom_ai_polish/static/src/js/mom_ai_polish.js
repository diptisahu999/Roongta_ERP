/** @odoo-module **/

import { onWillUnmount, useRef, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { MOMTrackingDashboard } from "@custom_mom_task/js/mom_tracking_dashboard";
import { VoiceSTTHandler } from "./voice_stt";
import { SarvamSTTHandler } from "./sarvam_stt";
import {
    MOM_POLISH_FIELDS,
    applyPolishedFields,
    applySmartFillResult,
    getMOMContextInfo,
} from "./mom_ai_actions";

patch(MOMTrackingDashboard.prototype, {
    setup() {
        super.setup(...arguments);
        this.aiAssistantInputRef = useRef("aiAssistantInput");

        this.aiPolishState = useState({
            polishingField: null, // "key_discussion" | "decisions" | "action_items" | "all" | "smart_fill" | null
            undoHistory: {},
            showAssistantBox: false,
            assistantNotes: "",
            interimTranscript: "",
            isListening: false,
            sttEngine: "", // "sarvam" | "browser" | ""
        });

        const sttCallbacks = {
            onStart: () => {
                this.aiPolishState.isListening = true;
                this.aiPolishState.interimTranscript = "";
            },
            onTranscript: (fullText) => {
                this.aiPolishState.assistantNotes = fullText;
            },
            onInterim: (interimText) => {
                this.aiPolishState.interimTranscript = interimText;
            },
            onError: (errCode) => {
                this.aiPolishState.isListening = false;
                this.aiPolishState.interimTranscript = "";
                if (errCode === "not-supported") {
                    this.notification.add(
                        "Voice recognition (STT) is not supported in this browser. Please use Chrome or Edge.",
                        { type: "warning" }
                    );
                } else if (errCode === "mic-denied" || errCode === "start-failed") {
                    this.notification.add("Could not access microphone for voice input.", { type: "danger" });
                } else if (errCode && errCode !== "aborted" && errCode !== "no-speech") {
                    this.notification.add(`Voice input error: ${errCode}`, { type: "warning" });
                }
            },
            onEnd: () => {
                this.aiPolishState.isListening = false;
                this.aiPolishState.interimTranscript = "";
            },
        };

        this._browserSTT = new VoiceSTTHandler({ lang: "en-IN", ...sttCallbacks });
        this._sarvamSTT = new SarvamSTTHandler(sttCallbacks);
        this._activeSTT = null;

        onWillUnmount(() => {
            this._stopAllSTT(false);
        });
    },

    _stopAllSTT(waitForFlush = true) {
        if (this._browserSTT && this._browserSTT.isActive) {
            this._browserSTT.stop();
        }
        if (this._sarvamSTT && this._sarvamSTT.isActive) {
            this._sarvamSTT.stop(waitForFlush);
        }
        this._activeSTT = null;
    },

    _resetAIPolishState() {
        this._stopAllSTT(false);
        if (!this.aiPolishState) return;
        this.aiPolishState.polishingField = null;
        this.aiPolishState.undoHistory = {};
        this.aiPolishState.showAssistantBox = false;
        this.aiPolishState.assistantNotes = "";
        this.aiPolishState.interimTranscript = "";
        this.aiPolishState.isListening = false;
        this.aiPolishState.sttEngine = "";
    },

    openNewMOMModal() {
        super.openNewMOMModal(...arguments);
        this._resetAIPolishState();
    },

    openEditMOMModal() {
        super.openEditMOMModal(...arguments);
        this._resetAIPolishState();
    },

    closeNewMOMModal() {
        this._resetAIPolishState();
        super.closeNewMOMModal(...arguments);
    },

    openAIAssistantForWrite() {
        this.aiPolishState.showAssistantBox = true;
        setTimeout(() => {
            if (this.aiAssistantInputRef.el) {
                this.aiAssistantInputRef.el.focus();
            }
        }, 40);
    },

    closeAIAssistantBox() {
        this._stopAllSTT(false);
        this.aiPolishState.showAssistantBox = false;
    },

    clearAIAssistantNotes() {
        this._stopAllSTT(false);
        this.aiPolishState.assistantNotes = "";
        this.aiPolishState.interimTranscript = "";
    },

    async toggleVoiceSTT() {
        if (this.aiPolishState.isListening) {
            this._stopAllSTT(true);
            return;
        }
        this.aiPolishState.showAssistantBox = true;

        let sttConfig = { provider: "browser" };
        try {
            sttConfig = (await this.orm.call("project.task.mom", "get_stt_config", [])) || { provider: "browser" };
        } catch (err) {
            console.warn("Could not fetch STT config, falling back to browser STT:", err);
        }

        if (sttConfig.provider === "sarvam" && sttConfig.api_key) {
            this.aiPolishState.sttEngine = "sarvam";
            this._activeSTT = this._sarvamSTT;
            await this._sarvamSTT.start(this.aiPolishState.assistantNotes, sttConfig);
        } else {
            this.aiPolishState.sttEngine = "browser";
            this._activeSTT = this._browserSTT;
            this._browserSTT.start(this.aiPolishState.assistantNotes);
        }
    },

    async smartFillMOMWithAI() {
        if (this.aiPolishState.polishingField) return;
        this._stopAllSTT(false);

        const combinedNotes = (this.aiPolishState.assistantNotes || "").trim();
        if (!combinedNotes) {
            this.notification.add("Please write or speak your meeting notes first.", { type: "warning" });
            return;
        }

        this.aiPolishState.assistantNotes = combinedNotes;
        this.aiPolishState.interimTranscript = "";
        this.aiPolishState.polishingField = "smart_fill";

        try {
            const availableUsers = (this.state.users || []).map((u) => ({ id: u.id, name: u.name }));
            const res = await this.orm.call("project.task.mom", "smart_fill_mom_from_notes", [], {
                raw_notes: combinedNotes,
                available_users: availableUsers,
                context_info: getMOMContextInfo(this),
            });

            if (!res || !res.success || !res.data) {
                this.notification.add((res && res.error) || "Could not organize MOM notes with AI.", {
                    type: "danger",
                });
                return;
            }

            const filledCount = applySmartFillResult(
                this.state.newMOM,
                this.aiPolishState.undoHistory,
                res.data
            );
            this.notification.add(
                filledCount > 0
                    ? "MOM fields organized and filled professionally by AI."
                    : "No new MOM details were extracted.",
                { type: filledCount > 0 ? "success" : "info" }
            );
        } catch (err) {
            console.error("MOM AI Smart-Fill error:", err);
            this.notification.add("Failed to reach AI service.", { type: "danger" });
        } finally {
            this.aiPolishState.polishingField = null;
        }
    },

    hasAnyMOMText() {
        const m = this.state.newMOM || {};
        return MOM_POLISH_FIELDS.some((field) => Boolean((m[field] || "").trim()));
    },

    canUndoPolish(fieldName) {
        return Boolean(
            this.aiPolishState &&
            Object.prototype.hasOwnProperty.call(this.aiPolishState.undoHistory, fieldName)
        );
    },

    undoPolishField(fieldName) {
        if (!this.canUndoPolish(fieldName)) return;
        this.state.newMOM[fieldName] = this.aiPolishState.undoHistory[fieldName];
        delete this.aiPolishState.undoHistory[fieldName];
        this.notification.add("Restored previous draft.", { type: "info" });
    },

    async polishSingleField(fieldName) {
        if (this.aiPolishState.polishingField) return;
        const currentText = (this.state.newMOM[fieldName] || "").trim();
        if (!currentText) {
            this.notification.add("Please write some notes in this field first.", { type: "warning" });
            return;
        }
        await this._runAIPolish({ [fieldName]: this.state.newMOM[fieldName] }, fieldName);
    },

    async polishAllMOMFields() {
        if (this.aiPolishState.polishingField) return;
        const payload = {};
        for (const fieldName of MOM_POLISH_FIELDS) {
            if ((this.state.newMOM[fieldName] || "").trim()) {
                payload[fieldName] = this.state.newMOM[fieldName];
            }
        }
        if (!Object.keys(payload).length) {
            this.notification.add(
                "Write notes in Discussion, Decisions, or Action Items before polishing.",
                { type: "warning" }
            );
            return;
        }
        await this._runAIPolish(payload, "all");
    },

    async _runAIPolish(fieldsPayload, loadingKey) {
        this.aiPolishState.polishingField = loadingKey;
        try {
            const res = await this.orm.call("project.task.mom", "polish_mom_fields", [], {
                fields_payload: fieldsPayload,
                context_info: getMOMContextInfo(this),
            });

            if (!res || !res.success || !res.polished) {
                this.notification.add((res && res.error) || "Could not polish text with AI.", {
                    type: "danger",
                });
                return;
            }

            const updatedCount = applyPolishedFields(
                this.state.newMOM,
                this.aiPolishState.undoHistory,
                res.polished
            );
            if (updatedCount > 0) {
                this.notification.add(
                    loadingKey === "all" ? `Polished ${updatedCount} section(s) with AI.` : "Text polished with AI.",
                    { type: "success" }
                );
            }
        } catch (err) {
            console.error("MOM AI Polish error:", err);
            this.notification.add("Failed to reach AI polish service.", { type: "danger" });
        } finally {
            this.aiPolishState.polishingField = null;
        }
    },
});
