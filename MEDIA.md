# Media pipeline

1. Stream uploads to a random temporary filename. Suggested local limits are 250 MB per file, 40 megapixels per image and 180 seconds per video. These are configurable application limits. Apply the actual destination limits separately.
2. Inspect signatures and decode with Pillow or FFprobe. Reject corrupt data, unsupported codecs and files with no usable visual stream. Check available disk space before rendering.
3. Hash the original. Apply orientation before stripping location metadata from exports. Preserve the original privately.
4. Offer original, square 1080×1080, portrait 1080×1350 and vertical 1080×1920 previews. Fit with padding by default. Show crop changes before approval. Avoid enlarging low-resolution originals without warning.
5. For video, prefer MP4 with H.264, yuv420p and AAC when audio exists. Keep silent videos silent. Preserve timing and check audio sync. Use argument arrays, processing deadlines and local inputs only.
6. Validate each rendered file against current provider format, size, duration and aspect constraints. If a destination cannot accept the file, explain why and offer export. Never turn an image into a video without owner selection.
7. Cache by original hash and render settings. Recheck the approved output hash before upload. Keep variants until pending or uncertain deliveries are resolved.
