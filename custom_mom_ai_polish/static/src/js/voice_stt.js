/** @odoo-module **/

/**
 * Lightweight browser Speech-to-Text (STT) wrapper using Web Speech API.
 * Used as fallback when SARVAM_API_KEY is not configured.
 */
export class VoiceSTTHandler {
    constructor({ lang = "en-IN", onStart, onTranscript, onInterim, onError, onEnd } = {}) {
        this.lang = lang;
        this.onStart = onStart || (() => {});
        this.onTranscript = onTranscript || (() => {});
        this.onInterim = onInterim || (() => {});
        this.onError = onError || (() => {});
        this.onEnd = onEnd || (() => {});

        this._recognizer = null;
        this._baseText = "";
        this._committedText = "";
        this._lastInterim = "";
    }

    static isSupported() {
        return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
    }

    get isActive() {
        return Boolean(this._recognizer);
    }

    start(existingText = "") {
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SpeechRecognition) {
            this.onError("not-supported");
            return false;
        }

        this.stop();
        const trimmed = (existingText || "").trim();
        this._baseText = trimmed ? `${trimmed} ` : "";
        this._committedText = "";
        this._lastInterim = "";

        const recognizer = new SpeechRecognition();
        recognizer.continuous = true;
        recognizer.interimResults = true;
        recognizer.maxAlternatives = 1;
        recognizer.lang = this.lang;
        this._recognizer = recognizer;

        recognizer.onstart = () => {
            this.onStart();
        };

        recognizer.onresult = (event) => {
            let finalText = "";
            let interimText = "";
            for (let i = 0; i < event.results.length; i++) {
                const piece = (event.results[i][0] && event.results[i][0].transcript) || "";
                if (event.results[i].isFinal) {
                    finalText += piece;
                } else {
                    interimText += piece;
                }
            }
            this._committedText = finalText;
            this._lastInterim = interimText;
            const liveText = `${this._baseText}${finalText}${interimText}`.replace(/\s+/g, " ").trimStart();
            this.onTranscript(liveText);
            this.onInterim(interimText.trim());
        };

        recognizer.onerror = (event) => {
            const errCode = (event && event.error) || "unknown";
            this._recognizer = null;
            this.onError(errCode);
        };

        recognizer.onend = () => {
            if (this._lastInterim) {
                const finalFull = `${this._baseText}${this._committedText}${this._lastInterim}`.replace(/\s+/g, " ").trimStart();
                this._lastInterim = "";
                this.onTranscript(finalFull);
            }
            this._recognizer = null;
            this.onEnd();
        };

        try {
            recognizer.start();
            return true;
        } catch (err) {
            console.error("Could not start SpeechRecognition:", err);
            this._recognizer = null;
            this.onError("start-failed");
            return false;
        }
    }

    stop() {
        if (this._recognizer) {
            const rec = this._recognizer;
            this._recognizer = null;
            try {
                rec.stop();
            } catch (_e) {
                this.onEnd();
            }
            return;
        }
        this.onEnd();
    }
}
