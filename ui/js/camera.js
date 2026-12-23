// One picture from the camera. The view is on screen for as long as the camera is on.

const LONG_SIDE = 1280;
const SETTLE_MS = 1200; // Cameras start dark and out of focus.
const START_MS = 8000;
const PROBLEMS = {
  NotFoundError: "no camera is connected",
  OverconstrainedError: "no camera is connected",
  NotAllowedError: "the computer's privacy settings do not let DEUS use the camera",
  TimeoutError: "the camera sent no picture",
  NotReadableError: "the camera is busy, perhaps in another program",
};

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export async function takePicture(view) {
  let stream;
  try {
    if (!navigator.mediaDevices) return { problem: "this computer does not give DEUS a camera" };
    stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: LONG_SIDE } } });
    view.srcObject = stream;
    view.hidden = false;
    await view.play();
    // Until the first real frame the size is a placeholder of two pixels.
    for (const start = performance.now(); view.videoWidth < 16; await wait(50)) {
      if (performance.now() - start > START_MS || stream.getVideoTracks()[0].readyState === "ended") throw new DOMException("", "TimeoutError");
    }
    await wait(SETTLE_MS);
    const scale = Math.min(1, LONG_SIDE / Math.max(view.videoWidth, view.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(view.videoWidth * scale);
    canvas.height = Math.round(view.videoHeight * scale);
    canvas.getContext("2d").drawImage(view, 0, 0, canvas.width, canvas.height);
    return { data: canvas.toDataURL("image/jpeg", 0.88).split(",")[1] };
  } catch (error) {
    return { problem: PROBLEMS[error.name] || String(error) };
  } finally {
    stream?.getTracks().forEach((track) => track.stop());
    view.srcObject = null;
    view.hidden = true;
  }
}
