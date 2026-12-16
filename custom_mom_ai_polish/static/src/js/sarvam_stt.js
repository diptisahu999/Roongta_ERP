/** @odoo-module **/

const TARGET_SAMPLE_RATE = 16000;
const CHUNK_SAMPLES = 4096;

function downsampleTo16k(float32Buffer, inputRate) {
    if (inputRate === TARGET_SAMPLE_RATE) {
        const out = new Int16Array(float32Buffer.length);
        for (let i = 0; i < float32Buffer.length; i++) {
            const s = Math.max(-1, Math.min(1, float32Buffer[i]));
            out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
        }
        return out;
    }
    const ratio = inputRate / TARGET_SAMPLE_RATE;
    const newLength = Math.round(float32Buffer.length / ratio);
    const out = new Int16Array(newLength);
    let offsetResult = 0;
    let offsetBuffer = 0;
    while (offsetResult < newLength) {
        const nextOffsetBuffer = Math.round((offsetResult + 1) * ratio);
        let accum = 0;
        let count = 0;
        for (let i = offsetBuffer; i < nextOffsetBuffer && i < float32Buffer.length; i++) {
            accum += float32Buffer[i];
            count += 1;
        }
        const sample = count > 0 ? accum / count : 0;
        const clamped = Math.max(-1, Math.min(1, sample));
        out[offsetResult] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
        offsetResult += 1;
        offsetBuffer = nextOffsetBuffer;
    }
    return out;
}

function pcm16ToBase64(pcm16Samples) {
    const bytes = new Uint8Array(pcm16Samples.buffer, pcm16Samples.byteOffset, pcm16Samples.byteLength);
    let binary = "";
    const step = 0x8000;
    for (let i = 0; i < bytes.length; i += step) {
        binary += String.fromCharCode(...bytes.subarray(i, i + step));
    }
    return btoa(binary);
}

/**
 * Sarvam AI real-time WebSocket STT client for browser mic streaming.
 */
export class SarvamSTTHandler {
    constructor({ onStart, onTranscript, onError, onEnd } = {}) {
        this.onStart = onStart || (() => {});
        this.onTranscript = onTranscript || (() => {});
        this.onError = onError || (() => {});
        this.onEnd = onEnd || (() => {});

        this._ws = null;
        this._stream = null;
        this._audioCtx = null;
        this._source = null;
        this._processor = null;
        this._closeTimer = null;
        this._baseText = "";
        this._segments = [];
        this._stopping = false;
    }

    static isSupported() {
        return Boolean(
            window.WebSocket &&
            navigator.mediaDevices &&
            navigator.mediaDevices.getUserMedia &&
            (window.AudioContext || window.webkitAudioContext)
        );
    }

    get isActive() {
        return Boolean(this._ws || this._stream);
    }

    async start(existingText = "", config = {}) {
        if (!SarvamSTTHandler.isSupported()) {
            this.onError("not-supported");
            return false;
        }
        if (!config.api_key) {
            this.onError("missing-api-key");
            return false;
        }

        this.stop(false);
        this._stopping = false;
        const trimmed = (existingText || "").trim();
        this._baseText = trimmed ? `${trimmed} ` : "";
        this._segments = [];

        let stream;
        try {
            stream = await navigator.mediaDevices.getUserMedia({
                audio: {
                    channelCount: 1,
                    echoCancellation: true,
                    noiseSuppression: true,
                },
            });
        } catch (err) {
            console.error("Microphone permission error:", err);
            this.onError("mic-denied");
            return false;
        }
        this._stream = stream;

        const params = new URLSearchParams({
            "language-code": config.language_code || "unknown",
            model: config.model || "saaras:v4",
            mode: config.mode || "transcribe",
            input_audio_codec: "pcm_s16le",
            sample_rate: String(TARGET_SAMPLE_RATE),
            vad_signals: "true",
            high_vad_sensitivity: "true",
            flush_signal: "true",
        });
        const wsUrl = `wss://api.sarvam.ai/speech-to-text/ws?${params.toString()}`;
        const ws = new WebSocket(wsUrl, [`api-subscription-key.${config.api_key}`]);
        this._ws = ws;

        ws.onopen = async () => {
            await this._startAudioCapture(stream, ws);
            this.onStart();
        };

        ws.onmessage = (event) => {
            try {
                const payload = JSON.parse(event.data);
                if (payload.type === "data" && payload.data && payload.data.transcript) {
                    const chunkText = payload.data.transcript.trim();
                    if (chunkText) {
                        this._segments.push(chunkText);
                        const fullText = `${this._baseText}${this._segments.join(" ")}`.trimStart();
                        this.onTranscript(fullText);
                    }
                } else if (payload.type === "error") {
                    const msg = (payload.data && (payload.data.message || payload.data.error)) || "sarvam-error";
                    this.onError(msg);
                }
            } catch (err) {
                console.warn("Sarvam STT message parse error:", err);
            }
        };

        ws.onerror = () => {
            this.onError("sarvam-ws-error");
            this._cleanupResources();
            this.onEnd();
        };

        ws.onclose = (event) => {
            if (!this._stopping && event && event.code && event.code !== 1000 && event.code !== 1005) {
                this.onError(`sarvam-closed-${event.code}`);
            }
            this._cleanupResources();
            this.onEnd();
        };

        return true;
    }

    async _startAudioCapture(stream, ws) {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        const audioCtx = new AudioCtx();
        if (audioCtx.state === "suspended") {
            await audioCtx.resume();
        }
        this._audioCtx = audioCtx;

        const source = audioCtx.createMediaStreamSource(stream);
        this._source = source;

        const processor = audioCtx.createScriptProcessor(CHUNK_SAMPLES, 1, 1);
        this._processor = processor;

        processor.onaudioprocess = (e) => {
            if (this._stopping || ws.readyState !== WebSocket.OPEN) return;
            const inputData = e.inputBuffer.getChannelData(0);
            const pcm16 = downsampleTo16k(inputData, audioCtx.sampleRate);
            const pcmB64 = pcm16ToBase64(pcm16);
            ws.send(
                JSON.stringify({
                    audio: {
                        data: pcmB64,
                        sample_rate: String(TARGET_SAMPLE_RATE),
                        encoding: "audio/wav",
                    },
                })
            );
        };

        source.connect(processor);
        processor.connect(audioCtx.destination);
    }

    stop(waitForFlush = true) {
        if (!this._ws && !this._stream) {
            this.onEnd();
            return;
        }
        this._stopping = true;
        this._stopAudioOnly();

        const ws = this._ws;
        if (waitForFlush && ws && ws.readyState === WebSocket.OPEN) {
            try {
                ws.send(JSON.stringify({ type: "flush" }));
            } catch (_e) {
                // ignore
            }
            this._closeTimer = setTimeout(() => {
                this._cleanupResources();
                this.onEnd();
            }, 800);
            return;
        }

        this._cleanupResources();
        this.onEnd();
    }

    _stopAudioOnly() {
        if (this._processor) {
            try {
                this._processor.disconnect();
            } catch (_e) {}
            this._processor.onaudioprocess = null;
            this._processor = null;
        }
        if (this._source) {
            try {
                this._source.disconnect();
            } catch (_e) {}
            this._source = null;
        }
        if (this._audioCtx) {
            try {
                this._audioCtx.close();
            } catch (_e) {}
            this._audioCtx = null;
        }
        if (this._stream) {
            this._stream.getTracks().forEach((t) => t.stop());
            this._stream = null;
        }
    }

    _cleanupResources() {
        if (this._closeTimer) {
            clearTimeout(this._closeTimer);
            this._closeTimer = null;
        }
        this._stopAudioOnly();
        if (this._ws) {
            const ws = this._ws;
            this._ws = null;
            ws.onopen = null;
            ws.onmessage = null;
            ws.onerror = null;
            ws.onclose = null;
            if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
                try {
                    ws.close(1000);
                } catch (_e) {}
            }
        }
    }
}
