const client = window.LivekitClient;
const container = document.getElementById("livekit-participants");
const status = document.getElementById("meeting-status");
const joinButton = document.getElementById("join-meeting");
const leaveButton = document.getElementById("leave-meeting");
const previewVideo = document.getElementById("meeting-preview");
const previewPlaceholder = document.getElementById("preview-placeholder");
const cameraButton = document.getElementById("toggle-camera");
const microphoneButton = document.getElementById("toggle-microphone");
const previewLabel = previewPlaceholder?.querySelector("span");
const prejoinView = document.getElementById("prejoin-view");
const inCallView = document.getElementById("in-call-view");
const videoGrid = document.getElementById("livekit-video-grid");
const inCallCameraButton = document.getElementById("in-call-camera");
const inCallMicrophoneButton = document.getElementById("in-call-microphone");
const inCallLeaveButton = document.getElementById("in-call-leave");
const inCallStatus = document.getElementById("in-call-status");
const csrfToken = document.querySelector(
    "#meeting-csrf-form [name=csrfmiddlewaretoken]"
)?.value;

let room;
let previewStream;
let cameraEnabled = true;
let microphoneEnabled = true;

function createTile(participantName, track, isLocal = false) {
    if (!track) return null;
    const tile = document.createElement("div");
    tile.className = "livekit-video-tile";
    tile.dataset.trackSid = track.trackSid || track.sid || "";

    const media = track.attach();
    media.autoplay = true;
    media.playsInline = true;
    if (isLocal) media.muted = true;
    tile.appendChild(media);

    const label = document.createElement("span");
    label.className = "livekit-tile-name";
    label.textContent = isLocal ? `${participantName} (Vous)` : participantName;
    tile.appendChild(label);
    return tile;
}

function enterInCallView() {
    prejoinView.hidden = true;
    inCallView.hidden = false;
    status.textContent = "Connecté.";
    inCallStatus.textContent = "Connecté";
    leaveButton.disabled = false;
    joinButton.disabled = true;
}

function setInCallCamera(enabled) {
    cameraEnabled = enabled;
    room?.localParticipant.setCameraEnabled(enabled);
    inCallCameraButton.classList.toggle("active", enabled);
}

function setInCallMicrophone(enabled) {
    microphoneEnabled = enabled;
    room?.localParticipant.setMicrophoneEnabled(enabled);
    inCallMicrophoneButton.classList.toggle("active", enabled);
}

inCallCameraButton?.addEventListener("click", () => {
    setInCallCamera(!cameraEnabled);
});

inCallMicrophoneButton?.addEventListener("click", () => {
    setInCallMicrophone(!microphoneEnabled);
});

inCallLeaveButton?.addEventListener("click", () => {
    leaveButton.click();
});

async function startPreview() {
    try {
        previewStream = await navigator.mediaDevices.getUserMedia({
            video: true,
            audio: true,
        });
        previewStream.getVideoTracks().forEach((track) => {
            track.enabled = cameraEnabled;
        });
        previewStream.getAudioTracks().forEach((track) => {
            track.enabled = microphoneEnabled;
        });
        previewVideo.srcObject = previewStream;
        previewVideo.classList.toggle("visible", cameraEnabled);
        previewPlaceholder.hidden = cameraEnabled;
    } catch (error) {
        status.textContent = "Autorisation caméra/microphone requise";
        previewPlaceholder.hidden = false;
        if (previewLabel) previewLabel.textContent = "Caméra inactive";
    }
}

cameraButton.addEventListener("click", () => {
    cameraEnabled = !cameraEnabled;
    previewStream?.getVideoTracks().forEach((track) => {
        track.enabled = cameraEnabled;
    });
    cameraButton.classList.toggle("active", cameraEnabled);
    previewVideo.classList.toggle("visible", cameraEnabled && Boolean(previewStream));
    previewPlaceholder.hidden = cameraEnabled && Boolean(previewStream);
});

microphoneButton.addEventListener("click", () => {
    microphoneEnabled = !microphoneEnabled;
    previewStream?.getAudioTracks().forEach((track) => {
        track.enabled = microphoneEnabled;
    });
    microphoneButton.classList.toggle("active", microphoneEnabled);
});

if (navigator.mediaDevices?.getUserMedia) {
    startPreview();
}

joinButton.addEventListener("click", async () => {
    joinButton.disabled = true;
    status.textContent = "Connexion…";

    try {
        const response = await fetch(container.dataset.tokenUrl, {
            method: "POST",
            headers: {
                "X-CSRFToken": csrfToken,
                Accept: "application/json",
            },
        });

        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || "Could not get a meeting token.");
        }

        room = new client.Room();

        room.on(client.RoomEvent.TrackSubscribed, (track, publication, participant) => {
            if (track.kind !== "video") return;
            videoGrid.appendChild(
                createTile(participant.name || participant.identity, track)
            );
        });

        room.on(client.RoomEvent.TrackUnsubscribed, (track) => {
            track.detach().forEach((element) => element.remove());
            videoGrid
                .querySelectorAll(`[data-track-sid="${track.sid || ""}"]`)
                .forEach((tile) => tile.remove());
        });

        await room.connect(data.server_url, data.token);
        await room.localParticipant.enableCameraAndMicrophone();
        if (typeof room.localParticipant.setCameraEnabled === "function") {
            await room.localParticipant.setCameraEnabled(cameraEnabled);
        }
        if (typeof room.localParticipant.setMicrophoneEnabled === "function") {
            await room.localParticipant.setMicrophoneEnabled(microphoneEnabled);
        }

        previewStream?.getTracks().forEach((track) => track.stop());
        previewStream = null;
        previewVideo.srcObject = null;
        previewVideo.classList.remove("visible");
        previewPlaceholder.hidden = false;

        enterInCallView();
        const localVideo = room.localParticipant
            .getTrackPublications()
            .find((publication) => publication.track?.kind === "video")?.track;
        const localTile = createTile(
            room.localParticipant.name || room.localParticipant.identity,
            localVideo,
            true
        );
        if (localTile) videoGrid.appendChild(localTile);
    } catch (error) {
        status.textContent = `Could not join: ${error.message}`;
        joinButton.disabled = false;
    }
});

leaveButton.addEventListener("click", () => {
    room?.disconnect();
    room = null;
    container.replaceChildren();
    videoGrid?.replaceChildren();
    prejoinView.hidden = false;
    inCallView.hidden = true;
    status.textContent = "Déconnecté.";
    joinButton.disabled = false;
    leaveButton.disabled = true;
    startPreview();
});