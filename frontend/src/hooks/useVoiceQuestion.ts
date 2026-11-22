import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api/client';
import { useI18n } from '../i18n/I18nProvider';
import type { Language, VoiceEventType, VoiceQuestionError } from '../types';
import type { SpeechRecognitionLike } from '../types/speech';

const RECOGNITION_LOCALES: Record<Language, string> = {
  en: 'en-PH',
  fil: 'fil-PH',
  ceb: 'fil-PH',
};
const LISTENING_TIMEOUT_MS = 20_000;
const MAX_TRANSCRIPT_LENGTH = 500;

function speechErrorToState(code: string): VoiceQuestionError {
  if (code === 'no-speech') {
    return 'no-speech';
  }
  if (code === 'not-allowed' || code === 'service-not-allowed') {
    return 'permission';
  }
  if (code === 'network') {
    return 'network';
  }
  return 'error';
}

export function useVoiceQuestion() {
  const { language } = useI18n();
  const [isOpen, setIsOpen] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [error, setError] = useState<VoiceQuestionError | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const timerRef = useRef<number | null>(null);
  const startedAtRef = useRef<number | null>(null);
  const hasResultRef = useRef(false);
  const timedOutRef = useRef(false);
  const transcriptUsedRef = useRef(false);
  const errorRef = useRef<VoiceQuestionError | null>(null);
  const isSupported = useMemo(
    () => Boolean(window.SpeechRecognition ?? window.webkitSpeechRecognition),
    [],
  );

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const setVoiceError = useCallback((next: VoiceQuestionError | null) => {
    errorRef.current = next;
    setError(next);
  }, []);

  const emitEvent = useCallback(
    (eventType: VoiceEventType, errorCode: string | null = null) => {
      const durationMs =
        startedAtRef.current === null ? null : Math.max(0, Date.now() - startedAtRef.current);
      void api.sendVoiceEvent({
        event_type: eventType,
        language,
        error_code: errorCode,
        duration_ms: durationMs,
      });
    },
    [language],
  );

  const releaseRecognition = useCallback(() => {
    const recognition = recognitionRef.current;
    recognitionRef.current = null;
    if (!recognition) {
      return;
    }
    recognition.onresult = null;
    recognition.onerror = null;
    recognition.onend = null;
  }, []);

  const open = useCallback(() => {
    setIsOpen(true);
    setIsListening(false);
    setTranscript('');
    setVoiceError(null);
    startedAtRef.current = null;
    hasResultRef.current = false;
    timedOutRef.current = false;
    transcriptUsedRef.current = false;
  }, [setVoiceError]);

  const startListening = useCallback(() => {
    if (!isSupported || isListening) {
      return;
    }
    if (navigator.onLine === false) {
      setVoiceError('offline');
      emitEvent('offline');
      return;
    }

    const Recognition = window.SpeechRecognition ?? window.webkitSpeechRecognition;
    if (!Recognition) {
      return;
    }

    const recognition = new Recognition();
    recognition.lang = RECOGNITION_LOCALES[language];
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    startedAtRef.current = Date.now();
    hasResultRef.current = false;
    timedOutRef.current = false;
    transcriptUsedRef.current = false;
    setTranscript('');
    setVoiceError(null);

    recognition.onresult = (event) => {
      let finalText = '';
      let interimText = '';
      for (let index = 0; index < event.results.length; index += 1) {
        const result = event.results[index];
        const value = result?.[0]?.transcript ?? '';
        if (result?.isFinal) {
          finalText += `${value} `;
        } else {
          interimText += `${value} `;
        }
      }
      const spoken = (finalText || interimText).trim().slice(0, MAX_TRANSCRIPT_LENGTH);
      if (!spoken) {
        return;
      }
      setTranscript(spoken);
      if (finalText.trim()) {
        hasResultRef.current = true;
        clearTimer();
        setIsListening(false);
        recognitionRef.current = null;
      }
    };

    recognition.onerror = (event) => {
      clearTimer();
      setIsListening(false);
      const voiceError = speechErrorToState(event.error);
      setVoiceError(voiceError);
      emitEvent('error', event.error || 'speech_error');
      recognitionRef.current = null;
    };

    recognition.onend = () => {
      clearTimer();
      setIsListening(false);
      recognitionRef.current = null;
      if (!hasResultRef.current && !errorRef.current && !timedOutRef.current) {
        setVoiceError('no-speech');
        emitEvent('error', 'no-speech');
      }
    };

    recognitionRef.current = recognition;
    setIsListening(true);
    try {
      recognition.start();
      emitEvent('started');
    } catch {
      clearTimer();
      setIsListening(false);
      recognitionRef.current = null;
      setVoiceError('error');
      emitEvent('error', 'start_failed');
      return;
    }

    timerRef.current = window.setTimeout(() => {
      timedOutRef.current = true;
      clearTimer();
      setIsListening(false);
      setVoiceError('timeout');
      emitEvent('timeout', 'listening_timeout');
      recognitionRef.current?.abort();
      recognitionRef.current = null;
    }, LISTENING_TIMEOUT_MS);
  }, [clearTimer, emitEvent, isListening, isSupported, language, setVoiceError]);

  const stopListening = useCallback(() => {
    if (!recognitionRef.current) {
      return;
    }
    clearTimer();
    setIsListening(false);
    recognitionRef.current.stop();
  }, [clearTimer]);

  const useQuestion = useCallback(() => {
    const spoken = transcript.trim();
    if (!spoken) {
      return null;
    }
    transcriptUsedRef.current = true;
    emitEvent('submitted');
    clearTimer();
    recognitionRef.current?.abort();
    releaseRecognition();
    setIsListening(false);
    setIsOpen(false);
    return spoken;
  }, [clearTimer, emitEvent, releaseRecognition, transcript]);

  const close = useCallback(() => {
    clearTimer();
    if (!transcriptUsedRef.current && startedAtRef.current !== null) {
      emitEvent('cancelled');
    }
    setIsListening(false);
    recognitionRef.current?.abort();
    releaseRecognition();
    setIsOpen(false);
    setTranscript('');
    setVoiceError(null);
  }, [clearTimer, emitEvent, releaseRecognition, setVoiceError]);

  useEffect(
    () => () => {
      clearTimer();
      recognitionRef.current?.abort();
      releaseRecognition();
    },
    [clearTimer, releaseRecognition],
  );

  return {
    isOpen,
    isListening,
    isSupported,
    transcript,
    error,
    open,
    startListening,
    stopListening,
    useQuestion,
    close,
  };
}
