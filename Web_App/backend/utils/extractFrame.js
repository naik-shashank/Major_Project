const { execFile } = require("child_process");
const fs = require("fs");
const path = require("path");
const os = require("os");
const ffmpegPath = require("ffmpeg-static");

/**
 * Extracts the first frame from a video buffer using ffmpeg.
 * Writes the video to a temp file, runs ffmpeg, reads the output frame, and cleans up.
 * @param {Buffer} videoBuffer - The video file buffer from multer
 * @returns {Promise<Buffer>} - The first frame as a JPEG buffer
 */
exports.extractFirstFrame = (videoBuffer) => {
  return new Promise((resolve, reject) => {
    const tmpDir = os.tmpdir();
    const videoPath = path.join(tmpDir, `video_${Date.now()}.mp4`);
    const framePath = path.join(tmpDir, `frame_${Date.now()}.jpg`);

    // Write video buffer to a temp file
    fs.writeFileSync(videoPath, videoBuffer);

    // Use ffmpeg to extract the first frame
    execFile(
      ffmpegPath,
      [
        "-i", videoPath,
        "-frames:v", "1",
        "-q:v", "2",
        "-y",
        framePath,
      ],
      (error) => {
        // Clean up the temp video file
        try { fs.unlinkSync(videoPath); } catch (_) {}

        if (error) {
          // Clean up frame file on error too
          try { fs.unlinkSync(framePath); } catch (_) {}
          return reject(new Error("Failed to extract frame from video: " + error.message));
        }

        try {
          const frameBuffer = fs.readFileSync(framePath);
          fs.unlinkSync(framePath);
          resolve(frameBuffer);
        } catch (readErr) {
          reject(new Error("Failed to read extracted frame: " + readErr.message));
        }
      }
    );
  });
};
