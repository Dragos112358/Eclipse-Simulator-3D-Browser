#!/usr/bin/env python3
"""Install the browser Video / Timelapse Export menu into Eclipse Simulator."""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

MARKER = "VIDEO_EXPORT_MENU_V1"

HELPERS = r'''

type VideoExportMode = 'timelapse' | 'live';
type VideoExportFormat = 'auto' | 'webm' | 'mp4';
type ScreenshotFormat = 'png' | 'jpeg' | 'webp';
type VideoExportSession = {
  viewer: Viewer;
  mode: VideoExportMode;
  recorder: MediaRecorder;
  stream: MediaStream;
  canvas: HTMLCanvasElement;
  context: CanvasRenderingContext2D;
  chunks: Blob[];
  startTime: Date;
  stopTime: Date | null;
  previousResolutionScale: number;
  previousClockMultiplier: number;
  previousClockShouldAnimate: boolean;
  previousClockTime: JulianDate;
  previousDroneEntityShow: boolean;
  previousDroneModelShow: boolean;
  lastUiUpdate: number;
  finalized: boolean;
  completedNaturally: boolean;
  removePostRender: (() => void) | null;
};

function videoExportUtcFields(value: Date): { date: string; time: string } {
  const year = value.getUTCFullYear();
  const yearText = year >= 0 && year <= 9999
    ? String(year).padStart(4, '0')
    : `${year < 0 ? '-' : '+'}${String(Math.abs(year)).padStart(6, '0')}`;
  const month = String(value.getUTCMonth() + 1).padStart(2, '0');
  const day = String(value.getUTCDate()).padStart(2, '0');
  const hour = String(value.getUTCHours()).padStart(2, '0');
  const minute = String(value.getUTCMinutes()).padStart(2, '0');
  const second = String(value.getUTCSeconds()).padStart(2, '0');
  return { date: `${yearText}-${month}-${day}`, time: `${hour}:${minute}:${second}` };
}

function parseVideoExportUtc(dateValue: string, timeValue: string): Date | null {
  if (!/^(?:\d{4}|[+-]\d{6})-\d{2}-\d{2}$/.test(dateValue) || !/^\d{2}:\d{2}:\d{2}$/.test(timeValue)) return null;
  const parsed = new Date(`${dateValue}T${timeValue}Z`);
  if (Number.isNaN(parsed.getTime())) return null;
  const year = parsed.getUTCFullYear();
  if (year < -13000 || year > 17000) return null;
  const fields = videoExportUtcFields(parsed);
  return fields.date === dateValue && fields.time === timeValue ? parsed : null;
}

function supportedVideoMimeType(format: VideoExportFormat): string | null {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') return null;
  const candidates: Record<VideoExportFormat, string[]> = {
    auto: ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm', 'video/mp4;codecs=avc1.42E01E', 'video/mp4'],
    webm: ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'],
    mp4: ['video/mp4;codecs=avc1.42E01E', 'video/mp4'],
  };
  return candidates[format].find((candidate) => MediaRecorder.isTypeSupported(candidate)) ?? null;
}

function downloadVideoExportBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = fileName;
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

function drawVideoExportFrame(
  context: CanvasRenderingContext2D,
  source: HTMLCanvasElement,
  width: number,
  height: number,
): void {
  context.fillStyle = '#07111b';
  context.fillRect(0, 0, width, height);
  if (source.width < 1 || source.height < 1) return;
  // Fit without distortion. Non-16:9 browser windows receive subtle letterboxing.
  const scale = Math.min(width / source.width, height / source.height);
  const drawWidth = source.width * scale;
  const drawHeight = source.height * scale;
  context.imageSmoothingEnabled = true;
  context.imageSmoothingQuality = 'high';
  context.drawImage(source, (width - drawWidth) / 2, (height - drawHeight) / 2, drawWidth, drawHeight);
}

function waitForVideoExportRender(viewer: Viewer, onRendered?: () => void): Promise<void> {
  return new Promise((resolve, reject) => {
    let completed = false;
    let removeListener: (() => void) | undefined;
    let timeoutId = 0;
    const cleanup = () => {
      if (removeListener) removeListener();
      window.clearTimeout(timeoutId);
    };
    const finish = () => {
      if (completed) return;
      completed = true;
      cleanup();
      try {
        // Copy the WebGL canvas while Cesium is still inside postRender; outside
        // this callback some browsers may already have discarded the drawing buffer.
        onRendered?.();
        resolve();
      } catch (error) {
        reject(error);
      }
    };
    removeListener = viewer.scene.postRender.addEventListener(finish);
    timeoutId = window.setTimeout(() => {
      if (completed) return;
      completed = true;
      cleanup();
      reject(new Error('Timed out waiting for the Cesium scene to render a capture frame.'));
    }, 1800);
    viewer.scene.requestRender();
  });
}
'''

STATE_REFS = r'''
  // VIDEO_EXPORT_MENU_V1: capture state is kept outside React renders so the
  // Cesium render loop and MediaRecorder callbacks share one stable session.
  const videoExportRecorderRef = useRef<MediaRecorder | null>(null);
  const videoExportSessionRef = useRef<VideoExportSession | null>(null);
  const videoExportFrameLoopRef = useRef<number | null>(null);
  const videoExportStopRef = useRef<((completedNaturally?: boolean) => void) | null>(null);
  const videoExportHideDroneRef = useRef(false);
  const videoExportTimelapseLockRef = useRef(false);
'''

STATES = r'''
  const [videoExportOpen, setVideoExportOpen] = useState(false);
  const [videoExportMode, setVideoExportMode] = useState<VideoExportMode>('timelapse');
  const [videoExportStartDate, setVideoExportStartDate] = useState(INITIAL_DATE);
  const [videoExportStartTime, setVideoExportStartTime] = useState('12:00:00');
  const [videoExportStopDate, setVideoExportStopDate] = useState(INITIAL_DATE);
  const [videoExportStopTime, setVideoExportStopTime] = useState('14:00:00');
  const [videoExportLatitude, setVideoExportLatitude] = useState(String(INITIAL_LATITUDE));
  const [videoExportLongitude, setVideoExportLongitude] = useState(String(INITIAL_LONGITUDE));
  const [videoExportAltitude, setVideoExportAltitude] = useState('230');
  const [videoExportTarget, setVideoExportTarget] = useState('Free (None)');
  const [videoExportFov, setVideoExportFov] = useState('90');
  const [videoExportResolution, setVideoExportResolution] = useState<'1920x1080' | '3840x2160'>('1920x1080');
  const [videoExportFps, setVideoExportFps] = useState<'30' | '60'>('60');
  const [videoExportSpeed, setVideoExportSpeed] = useState('60');
  const [videoExportFormat, setVideoExportFormat] = useState<VideoExportFormat>('auto');
  const [videoExportScreenshotFormat, setVideoExportScreenshotFormat] = useState<ScreenshotFormat>('png');
  const [videoExportFileName, setVideoExportFileName] = useState('Eclipsa_Timelapse');
  const [videoExportHideDrone, setVideoExportHideDrone] = useState(true);
  const [videoExportRecording, setVideoExportRecording] = useState(false);
  const [videoExportBusy, setVideoExportBusy] = useState(false);
  const [videoExportProgress, setVideoExportProgress] = useState(0);
  const [videoExportStatus, setVideoExportStatus] = useState('Ready. The export contains the Cesium 3D scene, without HTML menus.');
  const [videoExportError, setVideoExportError] = useState('');
'''

OPEN_HANDLER = r'''

  const openVideoExport = useCallback(() => {
    const viewer = viewerRef.current;
    const now = viewer && !viewer.isDestroyed() ? JulianDate.toDate(viewer.clock.currentTime) : new Date();
    const end = new Date(now.getTime() + 2 * 60 * 60 * 1000);
    const startFields = videoExportUtcFields(now);
    const stopFields = videoExportUtcFields(end);
    const observer = droneStateRef.current;
    setVideoExportStartDate(startFields.date);
    setVideoExportStartTime(startFields.time);
    setVideoExportStopDate(stopFields.date);
    setVideoExportStopTime(stopFields.time);
    setVideoExportLatitude((observer?.latitude ?? droneTelemetry.latitude).toFixed(5));
    setVideoExportLongitude((observer?.longitude ?? droneTelemetry.longitude).toFixed(5));
    setVideoExportAltitude((observer?.altitude ?? droneTelemetry.absoluteAltitude).toFixed(1));
    setVideoExportTarget(opticsTargetRef.current);
    const frustum = viewer?.camera.frustum;
    if (frustum && 'fov' in frustum && typeof frustum.fov === 'number') {
      setVideoExportFov(String(CesiumMath.toDegrees(frustum.fov)));
    } else {
      setVideoExportFov(String(opticsFovRef.current));
    }
    setVideoExportProgress(0);
    setVideoExportError('');
    setVideoExportStatus('Ready. Choose a UTC interval for a timelapse, or Live for a manual recording.');
    setVideoExportOpen(true);
    setMainMenuOpen(false);
    setTimeControlOpen(false);
    setEclipsePanelOpen(false);
    setEclipseCalculatorOpen(false);
    setLocalCircumstancesOpen(false);
    opticsOpenRef.current = false;
    setOpticsOpen(false);
    setActiveMainMenuEntry('export');
  }, [droneTelemetry.latitude, droneTelemetry.longitude, droneTelemetry.absoluteAltitude]);
'''

SELECT_MENU_OLD = r'''    if (entry.id === 'optics') {
      openOptics();
      return;
    }
    if (entry.id === 'exit') {'''
SELECT_MENU_NEW = r'''    if (entry.id === 'optics') {
      openOptics();
      return;
    }
    if (entry.id === 'export') {
      openVideoExport();
      return;
    }
    if (entry.id === 'exit') {'''

SELECT_MENU_DEPS_OLD = "  }, [openTimeControl, openOptics]);"
SELECT_MENU_DEPS_NEW = "  }, [openTimeControl, openOptics, openVideoExport]);"

EXPORT_HANDLERS = r'''

  const applyVideoExportObserver = useCallback(() => {
    const viewer = viewerRef.current;
    const state = droneStateRef.current;
    if (!viewer || viewer.isDestroyed() || !state) {
      setVideoExportError('The 3D simulator is not ready yet.');
      return false;
    }
    const latitudeValue = Number(videoExportLatitude);
    const longitudeValue = Number(videoExportLongitude);
    const altitudeValue = Number(videoExportAltitude);
    if (![latitudeValue, longitudeValue, altitudeValue].every(Number.isFinite) ||
        latitudeValue < -90 || latitudeValue > 90 || longitudeValue < -180 || longitudeValue > 180 ||
        altitudeValue < -500 || altitudeValue > 100_000) {
      setVideoExportError('Enter valid coordinates: latitude −90…90°, longitude −180…180°, altitude −500…100,000 m.');
      return false;
    }

    const longitude = wrapLongitude(longitudeValue);
    const changed = Math.abs(state.latitude - latitudeValue) > 1e-7 ||
      Math.abs(state.longitude - longitude) > 1e-7 || Math.abs(state.altitude - altitudeValue) > 0.5;
    if (changed) {
      // The altitude field is the drone's absolute WGS84 height. Preserve its
      // current AGL reference offset, then re-anchor the stable ENU camera frame.
      const retainedOffset = clamp(droneAltitudeOffsetRef.current, DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
      droneAltitudeOffsetRef.current = retainedOffset;
      droneReferenceElevationRef.current = altitudeValue - retainedOffset;
      state.latitude = latitudeValue;
      state.longitude = longitude;
      state.altitude = altitudeValue;
      state.velocityEast = 0;
      state.velocityNorth = 0;
      state.velocityUp = 0;
      cameraAnchorTransformRef.current = null;
      cameraAnchorInverseRef.current = null;
      dronePointerRef.current.active = false;
      dronePointerRef.current.dx = 0;
      dronePointerRef.current.dy = 0;
      cameraModeRef.current = 'ground';
      setCameraMode('ground');
      viewer.entities.removeById('eclipse-observer');
      setLatitude(latitudeValue.toFixed(5));
      setLongitude(longitude.toFixed(5));
      setElevation(altitudeValue.toFixed(1));
      setDroneTelemetry((current) => ({
        ...current,
        altitude: retainedOffset,
        absoluteAltitude: altitudeValue,
        speed: 0,
        verticalSpeed: 0,
        latitude: latitudeValue,
        longitude,
      }));
    }
    viewer.scene.requestRender();
    return true;
  }, [videoExportLatitude, videoExportLongitude, videoExportAltitude]);

  const applyVideoExportCameraSettings = useCallback(() => {
    const requestedFov = Number(videoExportFov);
    if (!Number.isFinite(requestedFov) || requestedFov < 0.00001 || requestedFov > 135) {
      setVideoExportError('FOV must be between 0.00001° and 135°.');
      return false;
    }
    if (videoExportTarget === 'Free (None)') {
      if (opticsModeRef.current) restoreOpticsCamera();
      setOpticsTarget('Free (None)');
    } else {
      setOpticsTargetState(videoExportTarget);
    }
    setOpticsFovValue(requestedFov);
    setVideoExportError('');
    return true;
  }, [videoExportFov, videoExportTarget, restoreOpticsCamera, setOpticsTargetState, setOpticsFovValue]);

  const stopVideoRecording = useCallback(() => {
    videoExportStopRef.current?.(false);
  }, []);

  const startVideoRecording = useCallback(async () => {
    if (videoExportSessionRef.current || videoExportBusy) return;
    setVideoExportBusy(true);
    setVideoExportError('');
    setVideoExportProgress(0);
    setVideoExportStatus('Preparing the scene and checking the browser video encoder…');
    videoExportTimelapseLockRef.current = videoExportMode === 'timelapse';

    let session: VideoExportSession | null = null;
    let outputStream: MediaStream | null = null;
    let preStartSnapshot: { viewer: Viewer; resolutionScale: number; clockMultiplier: number; clockShouldAnimate: boolean; clockTime: JulianDate; droneEntityShow: boolean; droneModelShow: boolean } | null = null;
    try {
      const viewer = viewerRef.current;
      if (!viewer || viewer.isDestroyed()) throw new Error('The Cesium scene is not ready.');
      if (typeof MediaRecorder === 'undefined' || typeof HTMLCanvasElement.prototype.captureStream !== 'function') {
        throw new Error('This browser does not support canvas video recording. Use a recent Chrome, Edge, Firefox or Safari version.');
      }
      const mimeType = supportedVideoMimeType(videoExportFormat);
      if (!mimeType) {
        throw new Error(videoExportFormat === 'mp4'
          ? 'MP4 recording is not supported by this browser. Choose WEBM or AUTO.'
          : 'No supported MediaRecorder video format was found in this browser.');
      }
      if (!applyVideoExportObserver() || !applyVideoExportCameraSettings()) throw new Error('Correct the highlighted observer or camera settings first.');

      const outputSize = videoExportResolution === '3840x2160' ? { width: 3840, height: 2160 } : { width: 1920, height: 1080 };
      const fps = Number(videoExportFps);
      const mode = videoExportMode;
      let startTime = JulianDate.toDate(viewer.clock.currentTime);
      let stopTime: Date | null = null;
      let multiplier = 0;
      if (mode === 'timelapse') {
        const requestedStart = parseVideoExportUtc(videoExportStartDate, videoExportStartTime);
        const requestedStop = parseVideoExportUtc(videoExportStopDate, videoExportStopTime);
        if (!requestedStart || !requestedStop) throw new Error('Enter valid start and stop dates/times in UTC.');
        if (requestedStop.getTime() <= requestedStart.getTime()) throw new Error('The stop time must be later than the start time.');
        multiplier = Number(videoExportSpeed);
        if (!Number.isFinite(multiplier) || multiplier < 0.01 || multiplier > 3000) {
          throw new Error('Simulation multiplier must be between 0.01× and 3,000×.');
        }
        startTime = requestedStart;
        stopTime = requestedStop;
      }

      const previousResolutionScale = viewer.resolutionScale;
      const previousClockMultiplier = viewer.clock.multiplier;
      const previousClockShouldAnimate = viewer.clock.shouldAnimate;
      const previousClockTime = JulianDate.clone(viewer.clock.currentTime);
      const previousDroneEntityShow = droneEntityRef.current?.show ?? true;
      const previousDroneModelShow = droneModelRigRef.current?.model.show ?? true;
      preStartSnapshot = { viewer, resolutionScale: previousResolutionScale, clockMultiplier: previousClockMultiplier, clockShouldAnimate: previousClockShouldAnimate, clockTime: previousClockTime, droneEntityShow: previousDroneEntityShow, droneModelShow: previousDroneModelShow };

      if (mode === 'timelapse') {
        const observer = droneStateRef.current;
        if (!observer || !stopTime) throw new Error('The observer position is not available for the timelapse.');
        // Prime DE440 at the exact first UTC frame. The normal live refresh loop
        // then continues updating the five-point ECEF interpolation while time runs.
        const exactSample = await calculateCelestialPositions({
          year: startTime.getUTCFullYear(),
          month: startTime.getUTCMonth() + 1,
          day: startTime.getUTCDate(),
          hour: startTime.getUTCHours(),
          minute: startTime.getUTCMinutes(),
          second: startTime.getUTCSeconds() + startTime.getUTCMilliseconds() / 1000,
          latitude: observer.latitude,
          longitude: observer.longitude,
          elevation_m: observer.altitude,
        });
        if (viewerRef.current !== viewer || viewer.isDestroyed()) throw new Error('The 3D scene was closed before timelapse preparation completed.');
        celestialPositionsRef.current = exactSample.bodies;
        celestialSampleTimeRef.current = JulianDate.fromDate(startTime);
        celestialHorizonDipRef.current = exactSample.observer.horizon_dip_deg;
      }

      // Render at a higher Cesium resolution before downscaling/letterboxing into
      // the selected 16:9 export canvas. A capped scale avoids exhausting WebGL.
      const cssWidth = Math.max(1, viewer.canvas.clientWidth);
      const cssHeight = Math.max(1, viewer.canvas.clientHeight);
      const requestedScale = Math.min(outputSize.width / cssWidth, outputSize.height / cssHeight);
      viewer.resolutionScale = clamp(requestedScale, 1, 3);
      viewer.resize();

      videoExportHideDroneRef.current = videoExportHideDrone;
      if (videoExportHideDrone) {
        if (droneEntityRef.current) droneEntityRef.current.show = false;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = false;
      }

      if (mode === 'timelapse' && stopTime) {
        viewer.clock.shouldAnimate = false;
        if (!setViewerInstant(startTime, false)) throw new Error('Could not set the requested starting UTC instant.');
        viewer.clock.multiplier = multiplier;
        viewer.clock.shouldAnimate = true;
        clockPlayingRef.current = true;
        setPlaying(true);
        setTimeDirection('forward');
        setSimulationTime(startTime.toISOString().replace('T', ' ').replace('.000Z', ' UTC'));
      }
      const outputCanvas = document.createElement('canvas');
      outputCanvas.width = outputSize.width;
      outputCanvas.height = outputSize.height;
      const outputContext = outputCanvas.getContext('2d', { alpha: false });
      if (!outputContext) throw new Error('Could not create the video export canvas.');
      await waitForVideoExportRender(viewer, () => drawVideoExportFrame(outputContext, viewer.canvas, outputCanvas.width, outputCanvas.height));
      outputStream = outputCanvas.captureStream(fps);
      const videoBitsPerSecond = outputSize.width >= 3840 ? 32_000_000 : 16_000_000;
      const recorder = new MediaRecorder(outputStream, { mimeType, videoBitsPerSecond });
      session = {
        viewer,
        mode,
        recorder,
        stream: outputStream,
        canvas: outputCanvas,
        context: outputContext,
        chunks: [],
        startTime,
        stopTime,
        previousResolutionScale,
        previousClockMultiplier,
        previousClockShouldAnimate,
        previousClockTime,
        previousDroneEntityShow,
        previousDroneModelShow,
        lastUiUpdate: 0,
        finalized: false,
        completedNaturally: false,
        removePostRender: null,
      };
      videoExportSessionRef.current = session;
      videoExportRecorderRef.current = recorder;

      const finalize = (shouldDownload: boolean) => {
        if (session!.finalized) return;
        session!.finalized = true;
        if (videoExportFrameLoopRef.current !== null) {
          cancelAnimationFrame(videoExportFrameLoopRef.current);
          videoExportFrameLoopRef.current = null;
        }
        if (session!.mode === 'timelapse') {
          if (!viewer.isDestroyed()) {
            viewer.clock.multiplier = 0;
            viewer.clock.shouldAnimate = false;
            clockPlayingRef.current = false;
            setPlaying(false);
            setTimeDirection('pause');
            setSimulationTime(JulianDate.toDate(viewer.clock.currentTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC'));
          }
        } else if (!viewer.isDestroyed()) {
          viewer.clock.multiplier = session!.previousClockMultiplier;
          viewer.clock.shouldAnimate = session!.previousClockShouldAnimate;
          clockPlayingRef.current = session!.previousClockShouldAnimate;
          setPlaying(session!.previousClockShouldAnimate);
          setTimeDirection(session!.previousClockShouldAnimate
            ? (session!.previousClockMultiplier < 0 ? 'reverse' : 'forward')
            : 'pause');
        }
        if (droneEntityRef.current) droneEntityRef.current.show = session!.previousDroneEntityShow;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = session!.previousDroneModelShow;
        videoExportHideDroneRef.current = false;
        if (!viewer.isDestroyed()) {
          viewer.resolutionScale = session!.previousResolutionScale;
          viewer.resize();
          viewer.scene.requestRender();
        }
        if (session!.removePostRender) {
          session!.removePostRender();
          session!.removePostRender = null;
        }
        session!.stream.getTracks().forEach((track) => track.stop());
        if (shouldDownload) {
          const blob = new Blob(session!.chunks, { type: recorder.mimeType || mimeType });
          if (blob.size > 0) {
            const extension = (recorder.mimeType || mimeType).includes('mp4') ? 'mp4' : 'webm';
            const stem = videoExportFileName.trim().replace(/[\\/:*?"<>|]+/g, '_') || 'Eclipsa_Timelapse';
            downloadVideoExportBlob(blob, `${stem}.${extension}`);
            setVideoExportStatus(`Saved ${stem}.${extension} · ${(blob.size / (1024 * 1024)).toFixed(1)} MB · ${recorder.mimeType || mimeType}.`);
            setVideoExportProgress(100);
          } else {
            setVideoExportError('The browser returned an empty recording. Try a lower resolution or 30 FPS.');
            setVideoExportStatus('Recording ended without encoded frames.');
          }
        }
        videoExportSessionRef.current = null;
        videoExportTimelapseLockRef.current = false;
        videoExportRecorderRef.current = null;
        videoExportStopRef.current = null;
        setVideoExportRecording(false);
        setVideoExportBusy(false);
      };

      recorder.ondataavailable = (event: BlobEvent) => {
        if (event.data && event.data.size > 0) session!.chunks.push(event.data);
      };
      recorder.onerror = () => {
        setVideoExportError('The browser video encoder reported an error. Try 1080p, 30 FPS or WEBM.');
        setVideoExportStatus('Video encoder error. Finalizing the partial recording…');
        if (recorder.state !== 'inactive') {
          try { recorder.stop(); } catch { finalize(false); }
        } else {
          finalize(false);
        }
      };
      recorder.onstop = () => finalize(true);

      videoExportStopRef.current = (completedNaturally = false) => {
        if (!videoExportSessionRef.current || videoExportSessionRef.current !== session) return;
        session!.completedNaturally = completedNaturally;
        if (session!.mode === 'timelapse' && !viewer.isDestroyed()) {
          setViewerInstant(JulianDate.toDate(viewer.clock.currentTime), false);
          viewer.clock.multiplier = 0;
          viewer.clock.shouldAnimate = false;
          clockPlayingRef.current = false;
          setPlaying(false);
          setTimeDirection('pause');
        }
        setVideoExportStatus(completedNaturally ? 'UTC interval complete. Finalizing video…' : 'Stopping video…');
        if (recorder.state !== 'inactive') {
          try { recorder.stop(); } catch { finalize(false); }
        } else {
          finalize(true);
        }
      };

      recorder.start(1000);
      session.removePostRender = viewer.scene.postRender.addEventListener(() => {
        const activeSession = videoExportSessionRef.current;
        if (!activeSession || activeSession !== session || activeSession.finalized || viewer.isDestroyed()) return;
        try {
          drawVideoExportFrame(activeSession.context, viewer.canvas, activeSession.canvas.width, activeSession.canvas.height);
        } catch (drawError) {
          setVideoExportError(`Could not copy the Cesium frame: ${drawError instanceof Error ? drawError.message : String(drawError)}`);
          videoExportStopRef.current?.(false);
        }
      });
      setVideoExportRecording(true);
      setVideoExportBusy(false);
      setVideoExportStatus(mode === 'timelapse'
        ? `Recording timelapse · ${fps} FPS · ${multiplier.toLocaleString()}× simulation speed.`
        : `Recording live scene · ${fps} FPS · ${mimeType}.`);

      const pumpFrames = () => {
        const activeSession = videoExportSessionRef.current;
        if (!activeSession || activeSession !== session || activeSession.finalized) return;
        if (viewer.isDestroyed()) {
          videoExportStopRef.current?.(false);
          return;
        }
        if (activeSession.mode === 'timelapse' && activeSession.stopTime) {
          const currentMs = JulianDate.toDate(viewer.clock.currentTime).getTime();
          const startMs = activeSession.startTime.getTime();
          const stopMs = activeSession.stopTime.getTime();
          const progress = clamp((currentMs - startMs) / (stopMs - startMs), 0, 1);
          if (performance.now() - activeSession.lastUiUpdate > 350) {
            activeSession.lastUiUpdate = performance.now();
            setVideoExportProgress(progress * 100);
            setVideoExportStatus(`Timelapse ${Math.round(progress * 100)}% · ${JulianDate.toDate(viewer.clock.currentTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC')}`);
          }
          if (currentMs >= stopMs) {
            setViewerInstant(activeSession.stopTime, false);
            viewer.clock.multiplier = 0;
            viewer.clock.shouldAnimate = false;
            clockPlayingRef.current = false;
            setPlaying(false);
            setTimeDirection('pause');
            viewer.scene.requestRender();
            // Wait for Cesium to render the exact stop instant, copy that final
            // frame into the MediaRecorder canvas, then close the video stream.
            void waitForVideoExportRender(viewer, () => {
              if (activeSession.finalized || videoExportSessionRef.current !== activeSession) return;
              drawVideoExportFrame(activeSession.context, viewer.canvas, activeSession.canvas.width, activeSession.canvas.height);
            }).then(() => {
              if (viewer.isDestroyed() || activeSession.finalized || videoExportSessionRef.current !== activeSession) return;
              setVideoExportProgress(100);
              window.setTimeout(() => {
                if (!activeSession.finalized && videoExportSessionRef.current === activeSession) {
                  videoExportStopRef.current?.(true);
                }
              }, Math.ceil(1000 / Number(videoExportFps)) + 40);
            }).catch(() => videoExportStopRef.current?.(true));
            return;
          }
        }
        videoExportFrameLoopRef.current = requestAnimationFrame(pumpFrames);
      };
      videoExportFrameLoopRef.current = requestAnimationFrame(pumpFrames);
    } catch (startError) {
      const activeSession = videoExportSessionRef.current;
      if (activeSession && !activeSession.finalized) {
        activeSession.finalized = true;
        if (activeSession.removePostRender) {
          activeSession.removePostRender();
          activeSession.removePostRender = null;
        }
        activeSession.stream.getTracks().forEach((track) => track.stop());
        if (!activeSession.viewer.isDestroyed()) {
          activeSession.viewer.clock.currentTime = JulianDate.clone(activeSession.previousClockTime);
          activeSession.viewer.clock.multiplier = activeSession.previousClockMultiplier;
          activeSession.viewer.clock.shouldAnimate = activeSession.previousClockShouldAnimate;
          clockPlayingRef.current = activeSession.previousClockShouldAnimate;
          setPlaying(activeSession.previousClockShouldAnimate);
          setTimeDirection(activeSession.previousClockShouldAnimate
            ? (activeSession.previousClockMultiplier < 0 ? 'reverse' : 'forward')
            : 'pause');
          setSimulationTime(JulianDate.toDate(activeSession.previousClockTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC'));
          activeSession.viewer.resolutionScale = activeSession.previousResolutionScale;
          activeSession.viewer.resize();
          activeSession.viewer.scene.requestRender();
        }
        if (droneEntityRef.current) droneEntityRef.current.show = activeSession.previousDroneEntityShow;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = activeSession.previousDroneModelShow;
        videoExportHideDroneRef.current = false;
        videoExportSessionRef.current = null;
      } else if (preStartSnapshot) {
        const snapshot = preStartSnapshot;
        if (!snapshot.viewer.isDestroyed()) {
          snapshot.viewer.clock.currentTime = JulianDate.clone(snapshot.clockTime);
          snapshot.viewer.clock.multiplier = snapshot.clockMultiplier;
          snapshot.viewer.clock.shouldAnimate = snapshot.clockShouldAnimate;
          clockPlayingRef.current = snapshot.clockShouldAnimate;
          setPlaying(snapshot.clockShouldAnimate);
          setTimeDirection(snapshot.clockShouldAnimate
            ? (snapshot.clockMultiplier < 0 ? 'reverse' : 'forward')
            : 'pause');
          setSimulationTime(JulianDate.toDate(snapshot.clockTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC'));
          snapshot.viewer.resolutionScale = snapshot.resolutionScale;
          snapshot.viewer.resize();
          snapshot.viewer.scene.requestRender();
        }
        if (droneEntityRef.current) droneEntityRef.current.show = snapshot.droneEntityShow;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = snapshot.droneModelShow;
        videoExportHideDroneRef.current = false;
        if (outputStream) outputStream.getTracks().forEach((track) => track.stop());
      } else if (outputStream) {
        outputStream.getTracks().forEach((track) => track.stop());
      }
      videoExportRecorderRef.current = null;
      videoExportStopRef.current = null;
      videoExportTimelapseLockRef.current = false;
      setVideoExportRecording(false);
      setVideoExportBusy(false);
      setVideoExportError(startError instanceof Error ? startError.message : String(startError));
      setVideoExportStatus('Could not start video recording.');
      if (videoExportFrameLoopRef.current !== null) {
        cancelAnimationFrame(videoExportFrameLoopRef.current);
        videoExportFrameLoopRef.current = null;
      }
    }
  }, [videoExportBusy, videoExportFormat, videoExportResolution, videoExportFps, videoExportMode,
      videoExportStartDate, videoExportStartTime, videoExportStopDate, videoExportStopTime,
      videoExportSpeed, videoExportHideDrone, videoExportFileName, applyVideoExportObserver,
      applyVideoExportCameraSettings, setViewerInstant]);

  const takeVideoExportScreenshot = useCallback(async () => {
    if (videoExportBusy || videoExportSessionRef.current) return;
    setVideoExportBusy(true);
    setVideoExportError('');
    try {
      const viewer = viewerRef.current;
      if (!viewer || viewer.isDestroyed()) throw new Error('The Cesium scene is not ready.');
      if (!applyVideoExportObserver() || !applyVideoExportCameraSettings()) throw new Error('Correct the highlighted observer or camera settings first.');
      const outputSize = videoExportResolution === '3840x2160' ? { width: 3840, height: 2160 } : { width: 1920, height: 1080 };
      const previousResolutionScale = viewer.resolutionScale;
      const previousDroneEntityShow = droneEntityRef.current?.show ?? true;
      const previousDroneModelShow = droneModelRigRef.current?.model.show ?? true;
      videoExportHideDroneRef.current = videoExportHideDrone;
      try {
        const cssWidth = Math.max(1, viewer.canvas.clientWidth);
        const cssHeight = Math.max(1, viewer.canvas.clientHeight);
        const requestedScale = Math.min(outputSize.width / cssWidth, outputSize.height / cssHeight);
        viewer.resolutionScale = clamp(requestedScale, 1, 3);
        if (videoExportHideDrone) {
          if (droneEntityRef.current) droneEntityRef.current.show = false;
          if (droneModelRigRef.current) droneModelRigRef.current.model.show = false;
        }
        viewer.resize();
        const outputCanvas = document.createElement('canvas');
        outputCanvas.width = outputSize.width;
        outputCanvas.height = outputSize.height;
        const context = outputCanvas.getContext('2d', { alpha: false });
        if (!context) throw new Error('Could not create the screenshot canvas.');
        await waitForVideoExportRender(viewer, () => drawVideoExportFrame(context, viewer.canvas, outputCanvas.width, outputCanvas.height));
        const mimeType = videoExportScreenshotFormat === 'jpeg' ? 'image/jpeg'
          : videoExportScreenshotFormat === 'webp' ? 'image/webp' : 'image/png';
        const blob = await new Promise<Blob | null>((resolve) => {
          outputCanvas.toBlob(resolve, mimeType, videoExportScreenshotFormat === 'png' ? undefined : 0.94);
        });
        if (!blob) throw new Error(`The browser could not encode a ${videoExportScreenshotFormat.toUpperCase()} screenshot.`);
        const stem = videoExportFileName.trim().replace(/[\\/:*?"<>|]+/g, '_') || 'Eclipsa_Captura';
        const actualMime = blob.type || mimeType;
        const extension = actualMime === 'image/jpeg' ? 'jpg' : actualMime === 'image/webp' ? 'webp' : 'png';
        downloadVideoExportBlob(blob, `${stem}.${extension}`);
        setVideoExportStatus(`Screenshot saved · ${outputSize.width} × ${outputSize.height} · ${actualMime}.`);
      } finally {
        if (droneEntityRef.current) droneEntityRef.current.show = previousDroneEntityShow;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = previousDroneModelShow;
        videoExportHideDroneRef.current = false;
        if (!viewer.isDestroyed()) {
          viewer.resolutionScale = previousResolutionScale;
          viewer.resize();
          viewer.scene.requestRender();
        }
      }
    } catch (captureError) {
      setVideoExportError(captureError instanceof Error ? captureError.message : String(captureError));
      setVideoExportStatus('Screenshot capture failed.');
    } finally {
      setVideoExportBusy(false);
    }
  }, [videoExportBusy, videoExportResolution, videoExportScreenshotFormat, videoExportFileName,
      videoExportHideDrone, applyVideoExportObserver, applyVideoExportCameraSettings]);

  const closeVideoExport = useCallback(() => {
    if (videoExportSessionRef.current) {
      videoExportStopRef.current?.(false);
      setVideoExportStatus('Recording stopped. Finalizing the file before closing the export panel.');
      return;
    }
    setVideoExportOpen(false);
  }, []);
'''

POINTER_SELECTOR_OLD = "'.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .time-control-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'"
POINTER_SELECTOR_NEW = "'.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'"
WHEEL_SELECTOR_OLD = "'.optics-panel, .time-control-panel, .main-menu-panel, .eclipse-panel, .local-circumstances-panel, .location-placement-panel, input, textarea, select'"
WHEEL_SELECTOR_NEW = "'.optics-panel, .time-control-panel, .video-export-panel, .main-menu-panel, .eclipse-panel, .local-circumstances-panel, .location-placement-panel, input, textarea, select'"

VIDEO_EXPORT_JSX = r'''

      {videoExportOpen && (
        <aside className="video-export-panel" role="dialog" aria-label="Video and timelapse export">
          <header className="video-export-header">
            <div>
              <span className="video-export-kicker">CAPTURE · RENDER · DOWNLOAD</span>
              <h2>VIDEO / TIMELAPSE EXPORT</h2>
              <p>Capture the Cesium scene and save it locally.</p>
            </div>
            <button type="button" className="video-export-close" onClick={closeVideoExport} disabled={videoExportRecording || videoExportBusy} aria-label="Close video export">×</button>
          </header>
          <div className="video-export-content">
            <div className="video-export-mode-switch" role="group" aria-label="Recording mode">
              <button type="button" className={videoExportMode === 'timelapse' ? 'active' : ''} onClick={() => setVideoExportMode('timelapse')} disabled={videoExportRecording || videoExportBusy}>TIMELAPSE · UTC RANGE</button>
              <button type="button" className={videoExportMode === 'live' ? 'active' : ''} onClick={() => setVideoExportMode('live')} disabled={videoExportRecording || videoExportBusy}>LIVE RECORDING</button>
            </div>

            <section className="video-export-card">
              <div className="video-export-section-title"><span>1</span> RECORDING START TIME (UTC)</div>
              <div className="video-export-current-row"><span>Start date and time in UTC</span><button type="button" onClick={() => { const fields = videoExportUtcFields(JulianDate.toDate(viewerRef.current!.clock.currentTime)); setVideoExportStartDate(fields.date); setVideoExportStartTime(fields.time); }} disabled={!globeReady || videoExportRecording || videoExportBusy}>SET CURRENT TIME (LIVE)</button></div>
              <div className="video-export-date-row">
                <label>DATE<input type="text" inputMode="text" placeholder="YYYY-MM-DD or ±YYYYYY-MM-DD" value={videoExportStartDate} onChange={(event) => setVideoExportStartDate(event.target.value)} disabled={videoExportMode === 'live' || videoExportRecording || videoExportBusy}/></label>
                <label>UTC TIME<input type="time" step="1" value={videoExportStartTime} onChange={(event) => setVideoExportStartTime(event.target.value)} disabled={videoExportMode === 'live' || videoExportRecording || videoExportBusy}/></label>
              </div>
              <p className="video-export-hint">Gregorian UTC date. Extended years are accepted as -013000 or +017000 for the simulator's astronomical range.</p>
            </section>

            <section className="video-export-card">
              <div className="video-export-section-title"><span>2</span> RECORDING STOP TIME (UTC)</div>
              <div className="video-export-current-row"><span>Stop date and time in UTC</span><button type="button" onClick={() => { const fields = videoExportUtcFields(JulianDate.toDate(viewerRef.current!.clock.currentTime)); setVideoExportStopDate(fields.date); setVideoExportStopTime(fields.time); }} disabled={!globeReady || videoExportRecording || videoExportBusy || videoExportMode === 'live'}>SET CURRENT TIME (LIVE)</button></div>
              <div className="video-export-date-row">
                <label>DATE<input type="text" inputMode="text" placeholder="YYYY-MM-DD or ±YYYYYY-MM-DD" value={videoExportStopDate} onChange={(event) => setVideoExportStopDate(event.target.value)} disabled={videoExportMode === 'live' || videoExportRecording || videoExportBusy}/></label>
                <label>UTC TIME<input type="time" step="1" value={videoExportStopTime} onChange={(event) => setVideoExportStopTime(event.target.value)} disabled={videoExportMode === 'live' || videoExportRecording || videoExportBusy}/></label>
              </div>
              {videoExportMode === 'live'
                ? <p className="video-export-hint">Live mode records the current scene until you press STOP. The simulation clock keeps its existing speed.</p>
                : <div className="video-export-speed-row"><label>SIMULATION TIME MULTIPLIER (×)<input type="number" min="0.01" max="3000" step="0.01" value={videoExportSpeed} onChange={(event) => setVideoExportSpeed(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label><p>Example: 60× means one real second advances the astronomical clock by 60 simulated seconds.</p></div>}
            </section>

            <section className="video-export-card">
              <div className="video-export-section-title"><span>3</span> OBSERVER COORDINATES (GPS)</div>
              <div className="video-export-current-row"><span>Camera / drone observer position</span><button type="button" onClick={() => { const observer = droneStateRef.current; if (observer) { setVideoExportLatitude(observer.latitude.toFixed(5)); setVideoExportLongitude(observer.longitude.toFixed(5)); setVideoExportAltitude(observer.altitude.toFixed(1)); } }} disabled={!globeReady || videoExportRecording || videoExportBusy}>GET EXACT DRONE LOCATION</button></div>
              <div className="video-export-coordinate-grid">
                <label>LATITUDE<input inputMode="decimal" value={videoExportLatitude} onChange={(event) => setVideoExportLatitude(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label>
                <label>LONGITUDE<input inputMode="decimal" value={videoExportLongitude} onChange={(event) => setVideoExportLongitude(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label>
                <label>ALTITUDE · WGS84 (m)<input inputMode="decimal" value={videoExportAltitude} onChange={(event) => setVideoExportAltitude(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label>
              </div>
              <p className="video-export-hint">Changing these values moves the observer before capture. Altitude is the drone's absolute WGS84 height.</p>
            </section>

            <section className="video-export-card">
              <div className="video-export-section-title"><span>4</span> CAMERA & RENDER SETTINGS</div>
              <div className="video-export-camera-row">
                <label>CAMERA TARGET<select value={videoExportTarget} onChange={(event) => setVideoExportTarget(event.target.value)} disabled={videoExportRecording || videoExportBusy}>
                  <option>Free (None)</option><option>Sun</option><option>Moon</option><option>Mercury</option><option>Venus</option><option>Mars</option><option>Jupiter</option><option>Saturn</option><option>Uranus</option><option>Neptune</option>
                </select></label>
                <label>FOV · DEGREES<input type="number" min="0.00001" max="135" step="0.00001" value={videoExportFov} onChange={(event) => setVideoExportFov(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label>
              </div>
              <div className="video-export-camera-row three">
                <label>OUTPUT RESOLUTION<select value={videoExportResolution} onChange={(event) => setVideoExportResolution(event.target.value as '1920x1080' | '3840x2160')} disabled={videoExportRecording || videoExportBusy}><option value="1920x1080">1920 × 1080 (FHD)</option><option value="3840x2160">3840 × 2160 (4K)</option></select></label>
                <label>FRAME RATE<select value={videoExportFps} onChange={(event) => setVideoExportFps(event.target.value as '30' | '60')} disabled={videoExportRecording || videoExportBusy}><option value="30">30 FPS</option><option value="60">60 FPS</option></select></label>
                <label>VIDEO FORMAT<select value={videoExportFormat} onChange={(event) => setVideoExportFormat(event.target.value as VideoExportFormat)} disabled={videoExportRecording || videoExportBusy}><option value="auto">AUTO · WEBM / MP4</option><option value="webm">WEBM</option><option value="mp4" disabled={!supportedVideoMimeType('mp4')}>MP4{supportedVideoMimeType('mp4') ? '' : ' · NOT SUPPORTED'}</option></select></label>
              </div>
              <label className="video-export-checkbox"><input type="checkbox" checked={videoExportHideDrone} onChange={(event) => setVideoExportHideDrone(event.target.checked)} disabled={videoExportRecording || videoExportBusy}/> <span>Hide drone model in recording (Cinematic Mode)</span></label>
              <div className="video-export-filename-row"><label>OUTPUT FILE NAME<input value={videoExportFileName} onChange={(event) => setVideoExportFileName(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label></div>
              <p className="video-export-hint">The output is 16:9. If the browser window has a different aspect ratio, the scene is letterboxed without distortion. 4K may be upscaled if the display/GPU cannot render at native 4K.</p>
            </section>

            <section className="video-export-card screenshot-card">
              <div className="video-export-section-title"><span>5</span> SCREENSHOT SETTINGS</div>
              <div className="video-export-screenshot-row">
                <label>IMAGE FORMAT<select value={videoExportScreenshotFormat} onChange={(event) => setVideoExportScreenshotFormat(event.target.value as ScreenshotFormat)} disabled={videoExportBusy || videoExportRecording}><option value="png">PNG · LOSSLESS</option><option value="jpeg">JPEG · PHOTO</option><option value="webp">WEBP · COMPACT</option></select></label>
                <span>Same output resolution as selected above.</span>
              </div>
            </section>

            {videoExportRecording && <div className="video-export-progress"><div><span>{videoExportMode === 'timelapse' ? 'TIMELAPSE PROGRESS' : 'LIVE RECORDING'}</span><strong>{videoExportMode === 'timelapse' ? `${Math.round(videoExportProgress)}%` : 'REC'}</strong></div><div className="video-export-progress-track"><i style={{ width: `${videoExportMode === 'timelapse' ? videoExportProgress : 100}%` }}/></div></div>}
            {videoExportError && <div className="video-export-error" role="alert">{videoExportError}</div>}
            <div className="video-export-status" role="status">{videoExportStatus}</div>
          </div>
          <footer className="video-export-footer">
            {videoExportRecording
              ? <button type="button" className="video-export-stop" onClick={stopVideoRecording}>STOP RECORDING</button>
              : <button type="button" className="video-export-start" onClick={() => void startVideoRecording()} disabled={!globeReady || videoExportBusy}>{videoExportBusy ? 'PREPARING…' : videoExportMode === 'timelapse' ? 'START TIMELAPSE VIDEO' : 'START LIVE RECORDING'}</button>}
            <button type="button" className="video-export-screenshot" onClick={() => void takeVideoExportScreenshot()} disabled={!globeReady || videoExportBusy || videoExportRecording}>{videoExportBusy ? 'PLEASE WAIT…' : 'TAKE A SCREENSHOT'}</button>
            <small>Scene capture uses the Cesium canvas only · Browser-supported video codecs · Local download</small>
          </footer>
        </aside>
      )}
'''

CSS = r'''

/* VIDEO_EXPORT_MENU_V1 */
.video-export-panel {
  position: absolute; z-index: 20; top: 50%; left: 50%; display: flex; flex-direction: column;
  width: min(590px, calc(100vw - 28px)); max-height: calc(100dvh - 30px);
  transform: translate(-50%, -50%); overflow: hidden; border: 1px solid rgba(135, 174, 205, .46);
  border-radius: 3px; background: rgba(37, 37, 49, .98); color: #eef3f8;
  box-shadow: 0 22px 65px rgba(0,0,0,.62); font-family: 'DM Sans', sans-serif;
}
.video-export-header {
  min-height: 65px; display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
  padding: 11px 16px 9px; border-bottom: 1px solid rgba(190,205,220,.16); background: #53535e;
}
.video-export-kicker { color: #9bd2e7; font: 800 7px var(--mono, monospace); letter-spacing: .13em; }
.video-export-header h2 { margin: 3px 0 2px; color: #fff; font: 800 15px 'Space Grotesk', sans-serif; letter-spacing: .015em; }
.video-export-header p { margin: 0; color: #c1cbd4; font-size: 8px; }
.video-export-close { width: 25px; min-width: 25px; height: 25px; border: 0; background: transparent; color: #f04e54; font: 900 18px/1 Arial; cursor: pointer; }
.video-export-close:disabled { opacity: .35; cursor: not-allowed; }
.video-export-content { min-height: 0; flex: 1 1 auto; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; padding: 9px 12px; scrollbar-width: thin; scrollbar-color: #687889 #252531; }
.video-export-mode-switch { display: grid; grid-template-columns: 1fr 1fr; gap: 5px; }
.video-export-mode-switch button { min-height: 31px; border: 1px solid #53677c; border-radius: 2px; background: #343a47; color: #aebdca; font: 800 8px var(--mono, monospace); cursor: pointer; }
.video-export-mode-switch button.active { border-color: #68b7db; background: #315d79; color: #fff; }
.video-export-mode-switch button:disabled { opacity: .55; cursor: not-allowed; }
.video-export-card { padding: 8px 10px 9px; border: 1px solid rgba(177,190,204,.16); background: rgba(83,83,96,.43); }
.video-export-section-title { display: flex; align-items: center; gap: 7px; margin-bottom: 7px; color: #9dcce2; font: 800 8px var(--mono, monospace); letter-spacing: .045em; }
.video-export-section-title > span { display: grid; place-items: center; width: 17px; height: 17px; border-radius: 2px; background: #30556d; color: #d7efff; font-size: 8px; }
.video-export-current-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; color: #e3e7ec; font-size: 9px; font-weight: 700; }
.video-export-current-row button { min-height: 24px; padding: 0 9px; border: 1px solid #7fa8c8; border-radius: 2px; background: #557fa1; color: white; font: 800 7px var(--mono, monospace); cursor: pointer; }
.video-export-current-row button:disabled { opacity: .4; cursor: not-allowed; }
.video-export-date-row { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; }
.video-export-panel label { min-width: 0; display: flex; flex-direction: column; gap: 4px; color: #aebbc8; font: 800 7px var(--mono, monospace); letter-spacing: .055em; }
.video-export-panel input:not([type="checkbox"]), .video-export-panel select { width: 100%; min-width: 0; height: 29px; padding: 0 7px; border: 1px solid #414b5b; border-radius: 2px; outline: none; background: #292e3a; color: #edf2f7; font: 700 10px 'DM Sans', sans-serif; color-scheme: dark; }
.video-export-panel input:focus, .video-export-panel select:focus { border-color: #76c9e6; box-shadow: 0 0 0 1px rgba(118,201,230,.16); }
.video-export-panel input:disabled, .video-export-panel select:disabled { opacity: .55; }
.video-export-speed-row { display: grid; grid-template-columns: minmax(140px, .7fr) 1.3fr; align-items: end; gap: 9px; margin-top: 7px; }
.video-export-speed-row p { margin: 0 0 3px; color: #a4b1bd; font-size: 8px; line-height: 1.4; }
.video-export-coordinate-grid { display: grid; grid-template-columns: 1fr 1fr .8fr; gap: 7px; }
.video-export-hint { margin: 6px 0 0; color: #8e9ba8; font-size: 7px; line-height: 1.4; }
.video-export-camera-row { display: grid; grid-template-columns: 1.3fr .7fr; gap: 7px; margin-bottom: 7px; }
.video-export-camera-row.three { grid-template-columns: 1.2fr .65fr 1fr; }
.video-export-checkbox { display: flex !important; flex-direction: row !important; align-items: center; gap: 6px !important; margin: 2px 0 7px; color: #d2dbe3 !important; font: 700 8px 'DM Sans', sans-serif !important; letter-spacing: 0 !important; }
.video-export-checkbox input { width: 13px; height: 13px; margin: 0; accent-color: #75bfe1; }
.video-export-filename-row { margin-bottom: 4px; }
.video-export-screenshot-row { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; align-items: end; }
.video-export-screenshot-row > span { padding-bottom: 7px; color: #9aa8b4; font-size: 8px; }
.video-export-progress { padding: 7px 9px; border: 1px solid rgba(95,177,128,.36); background: rgba(37,88,58,.23); }
.video-export-progress > div:first-child { display: flex; justify-content: space-between; gap: 8px; color: #b9d8c6; font: 800 7px var(--mono, monospace); }
.video-export-progress strong { color: #fff; }
.video-export-progress-track { height: 5px; margin-top: 6px; overflow: hidden; border-radius: 4px; background: rgba(0,0,0,.28); }
.video-export-progress-track i { display: block; height: 100%; background: #43b66c; transition: width .18s linear; }
.video-export-error { padding: 7px 9px; border: 1px solid rgba(235,111,120,.5); background: rgba(116,34,43,.35); color: #ffc0c5; font: 8px/1.45 var(--mono, monospace); }
.video-export-status { padding: 6px 8px; background: rgba(8,14,23,.4); color: #aeb9c4; font: 7px/1.45 var(--mono, monospace); overflow-wrap: anywhere; }
.video-export-footer { display: flex; flex-direction: column; gap: 5px; padding: 7px 12px 9px; border-top: 1px solid rgba(177,190,204,.16); background: #292a35; }
.video-export-footer button { min-height: 38px; border: 1px solid transparent; border-radius: 2px; color: white; font: 800 9px var(--mono, monospace); cursor: pointer; }
.video-export-footer button:disabled { opacity: .5; cursor: not-allowed; }
.video-export-start { background: #348f49; border-color: #55b86e !important; }
.video-export-stop { background: #a92c36; border-color: #dc5360 !important; }
.video-export-screenshot { background: #557fa8; border-color: #83a9cf !important; }
.video-export-footer small { color: #798692; text-align: center; font: 6px var(--mono, monospace); }
@media (max-width: 620px) {
  .video-export-panel { width: calc(100vw - 12px); max-height: calc(100dvh - 12px); }
  .video-export-content { padding: 7px; gap: 6px; }
  .video-export-card { padding: 7px; }
  .video-export-camera-row.three { grid-template-columns: 1fr 1fr; }
  .video-export-camera-row.three label:first-child { grid-column: 1 / -1; }
  .video-export-coordinate-grid { grid-template-columns: 1fr 1fr; }
  .video-export-coordinate-grid label:last-child { grid-column: 1 / -1; }
  .video-export-current-row { align-items: flex-start; flex-direction: column; }
  .video-export-current-row button { width: 100%; }
  .video-export-speed-row { grid-template-columns: 1fr; }
}
'''


def find_project_files() -> tuple[Path, Path]:
    roots = []
    for root in (Path.cwd(), Path(__file__).resolve().parent):
        for candidate in (root, *root.parents):
            if candidate not in roots:
                roots.append(candidate)
    app_candidates: list[Path] = []
    for root in roots:
        app_candidates.extend([
            root / "src" / "App.tsx",
            root / "frontend" / "src" / "App.tsx",
            root / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
        ])
    app_path = next((p for p in app_candidates if p.is_file()), None)
    if app_path is None:
        # A controlled shallow search covers users launching the installer at the desktop project root.
        for root in roots[:3]:
            try:
                matches = list(root.glob("**/frontend/src/App.tsx"))
            except OSError:
                matches = []
            if matches:
                app_path = matches[0]
                break
    if app_path is None:
        raise FileNotFoundError("Could not find frontend/src/App.tsx. Run this installer from the web frontend folder.")
    css_candidates = [
        app_path.parent / "simulator-menus.css",
        app_path.parent / "style.css",
    ]
    css_path = next((p for p in css_candidates if p.is_file() and p.name == "simulator-menus.css"), None)
    if css_path is None:
        raise FileNotFoundError("Could not find src/simulator-menus.css next to App.tsx.")
    return app_path, css_path


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Anchor '{label}' expected once, found {count}. No files were changed.")
    return source.replace(old, new, 1)


def patch_app(source: str) -> str:
    if MARKER in source:
        raise RuntimeError("The Video Export patch marker already exists in App.tsx. No files were changed.")

    source = replace_once(
        source,
        "type LocalObserverSnapshot = {\n  latitude: number;\n  longitude: number;\n  elevationM: number;\n  dateTimeUtc: string;\n};",
        "type LocalObserverSnapshot = {\n  latitude: number;\n  longitude: number;\n  elevationM: number;\n  dateTimeUtc: string;\n};" + HELPERS,
        "local observer type block",
    )
    source = replace_once(source, "  const celestialHorizonDipRef = useRef(0);", "  const celestialHorizonDipRef = useRef(0);" + STATE_REFS, "Cesium ref block")
    source = replace_once(
        source,
        "  const [localObserverSnapshot, setLocalObserverSnapshot] = useState<LocalObserverSnapshot | null>(null);",
        "  const [localObserverSnapshot, setLocalObserverSnapshot] = useState<LocalObserverSnapshot | null>(null);" + STATES,
        "React state block",
    )
    source = replace_once(
        source,
        "        if (!active || viewerRef.current !== currentViewer || currentViewer.isDestroyed()) return;\n\n        celestialPositionsRef.current = sample.bodies;",
        "        if (!active || viewerRef.current !== currentViewer || currentViewer.isDestroyed()) return;\n        // A time jump (including the start of a timelapse) can overtake an older\n        // network request. Do not let an out-of-window response replace a newer\n        // DE440 sample and pin celestial bodies at the interpolation clamp.\n        const responseClockOffset = JulianDate.secondsDifference(currentViewer.clock.currentTime, ephemerisSampleTime);\n        if (Math.abs(responseClockOffset) > CELESTIAL_ECEF_MAX_OFFSET_SECONDS) {\n          scheduleNext(0);\n          return;\n        }\n\n        celestialPositionsRef.current = sample.bodies;",
        "stale DE440 response guard",
    )
    source = replace_once(
        source,
        "            bodyNode,\n            rotorNodes: resolvedRotorNodes,\n            bodyBaseMatrix: Matrix4.clone(bodyNode.originalMatrix, new Matrix4()),\n            rotorBaseMatrices: resolvedRotorNodes.map((node) => Matrix4.clone(node.originalMatrix, new Matrix4())),\n            modelMatrix: Matrix4.clone(initialModelMatrix, new Matrix4()),\n            spinAngle: 0,\n          };\n          droneVisualPitchRef.current = 0;",
        "            bodyNode,\n            rotorNodes: resolvedRotorNodes,\n            bodyBaseMatrix: Matrix4.clone(bodyNode.originalMatrix, new Matrix4()),\n            rotorBaseMatrices: resolvedRotorNodes.map((node) => Matrix4.clone(node.originalMatrix, new Matrix4())),\n            modelMatrix: Matrix4.clone(initialModelMatrix, new Matrix4()),\n            spinAngle: 0,\n          };\n          if (videoExportHideDroneRef.current && droneModelRigRef.current) {\n            droneModelRigRef.current.model.show = false;\n          }\n          droneVisualPitchRef.current = 0;",
        "late-loaded drone visibility during export",
    )
    source = replace_once(
        source,
        "          const isDown = (code: string, fallback: string) => keys.has(code) || keys.has(fallback);",
        "          const timelapseCaptureActive = videoExportTimelapseLockRef.current || videoExportSessionRef.current?.mode === 'timelapse';\n          if (timelapseCaptureActive) {\n            state.velocityEast = 0;\n            state.velocityNorth = 0;\n            state.velocityUp = 0;\n            dronePointerRef.current.active = false;\n            dronePointerRef.current.dx = 0;\n            dronePointerRef.current.dy = 0;\n          }\n          const isDown = (code: string, fallback: string) => !timelapseCaptureActive && (keys.has(code) || keys.has(fallback));",
        "timelapse observer lock",
    )
    source = replace_once(source, "  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {", OPEN_HANDLER + "\n  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {", "main menu callback")
    source = replace_once(source, SELECT_MENU_OLD, SELECT_MENU_NEW, "video export menu branch")
    source = replace_once(source, SELECT_MENU_DEPS_OLD, SELECT_MENU_DEPS_NEW, "main menu callback dependencies")
    source = replace_once(source, "'.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .time-control-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'", POINTER_SELECTOR_NEW, "pointer event exclusions")
    source = replace_once(source, "'.optics-panel, .time-control-panel, .main-menu-panel, .eclipse-panel, .local-circumstances-panel, .location-placement-panel, input, textarea, select'", WHEEL_SELECTOR_NEW, "wheel event exclusions")
    source = replace_once(source, "  const resultTitle = result?.eclipse_visible", EXPORT_HANDLERS + "\n  const resultTitle = result?.eclipse_visible", "export callback insertion")
    source = replace_once(source, "      {localCircumstancesOpen && (", VIDEO_EXPORT_JSX + "\n\n      {localCircumstancesOpen && (", "video export panel JSX")
    return source


def patch_css(source: str) -> str:
    if "/* VIDEO_EXPORT_MENU_V1 */" in source:
        raise RuntimeError("The Video Export CSS marker already exists. No files were changed.")
    return source.rstrip() + CSS + "\n"


def main() -> int:
    try:
        app_path, css_path = find_project_files()
        original_app = app_path.read_text(encoding="utf-8-sig")
        original_css = css_path.read_text(encoding="utf-8-sig")
        patched_app = patch_app(original_app)
        patched_css = patch_css(original_css)

        backup_root = Path.home() / ".eclipse-simulator-backups" / f"video-export-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        backup_root.mkdir(parents=True, exist_ok=True)
        shutil.copy2(app_path, backup_root / "App.tsx")
        shutil.copy2(css_path, backup_root / "simulator-menus.css")

        def atomic_write(path: Path, content: str) -> None:
            fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(content)
                os.replace(temp_name, path)
            except Exception:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise

        atomic_write(app_path, patched_app)
        atomic_write(css_path, patched_css)
        print("[OK] Video / Timelapse Export menu installed.")
        print(f"[OK] App.tsx: {app_path}")
        print(f"[OK] CSS: {css_path}")
        print(f"[OK] Backup: {backup_root}")
        print("[INFO] Screenshot: PNG / JPEG / WebP download at FHD or 4K output size.")
        print("[INFO] Video: browser-supported WebM; MP4 only when MediaRecorder advertises MP4 support.")
        print("[INFO] Timelapse advances Cesium UTC time at the selected multiplier and stops at the selected end time.")
        print("[NEXT] Run: npm run build")
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
