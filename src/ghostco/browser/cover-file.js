// Prepare a local draft. Only the separate Save action may send it.
async function ghostCoverFile(file) {
    const invalid = () => { throw new Error('invalid'); };
    const tooLarge = () => { throw new Error('size'); };
    if (!(file instanceof File) || !file.size) invalid();
    if (file.size > 8 * 1024 * 1024) tooLarge();

    function checkDimensions(width, height) {
        if (!width || !height) invalid();
        if (width > 16384 || height > 16384 || width * height > 32000000) tooLarge();
    }

    // Check signatures and encoded dimensions before allocating a decoded bitmap.
    function inspect(buffer) {
        const view = new DataView(buffer);
        const end = view.byteLength;
        const byte = i => view.getUint8(i);
        const word = i => view.getUint16(i);
        const tag = i => String.fromCharCode(byte(i), byte(i + 1), byte(i + 2), byte(i + 3));
        if (file.type === 'image/png') {
            if (view.getUint32(0) !== 0x89504e47 || view.getUint32(4) !== 0x0d0a1a0a ||
                view.getUint32(8) !== 13 || tag(12) !== 'IHDR' || tag(end - 8) !== 'IEND' ||
                view.getUint32(end - 4) !== 0xae426082) invalid();
            return checkDimensions(view.getUint32(16), view.getUint32(20));
        }
        if (file.type === 'image/jpeg') {
            if (word(0) !== 0xffd8 || word(end - 2) !== 0xffd9) invalid();
            // Skip length-prefixed APP (including EXIF), table and comment segments.
            for (let i = 2; i < end - 2;) {
                if (byte(i++) !== 0xff) invalid();
                for (; i < end && byte(i) === 0xff; i++) {}
                const marker = byte(i++);
                const length = word(i);
                if (length < 2 || i + length > end || marker === 0xda) invalid();
                if ([0xc0, 0xc1, 0xc2].includes(marker)) {
                    if (length < 8) invalid();
                    return checkDimensions(word(i + 5), word(i + 3));
                }
                i += length;
            }
            invalid();
        }
        if (file.type !== 'image/webp' || tag(0) !== 'RIFF' || tag(8) !== 'WEBP' ||
            view.getUint32(4, true) !== end - 8) invalid();
        const little24 = i => view.getUint16(i, true) + byte(i + 2) * 65536;
        const chunk = tag(12);
        if (chunk === 'VP8X') return checkDimensions(little24(24) + 1, little24(27) + 1);
        if (chunk === 'VP8L' && byte(20) === 0x2f) {
            const bits = view.getUint32(21, true);
            return checkDimensions((bits & 16383) + 1, ((bits >>> 14) & 16383) + 1);
        }
        if (chunk === 'VP8 ' && little24(23) === 0x2a019d) {
            return checkDimensions(view.getUint16(26, true) & 16383,
                view.getUint16(28, true) & 16383);
        }
        invalid();
    }

    let bitmap;
    try {
        const buffer = await file.arrayBuffer();
        inspect(buffer);
        bitmap = await createImageBitmap(new Blob([buffer], {type: file.type}),
            {imageOrientation: 'from-image'});
        const {width, height} = bitmap;
        checkDimensions(width, height);
        const canvas = document.createElement('canvas');
        for (const w of [1200, 900, 600, 450, 300]) {
            const h = w / 3;
            canvas.width = w;
            canvas.height = h;
            const ctx = canvas.getContext('2d');
            ctx.imageSmoothingQuality = 'high';
            const scale = Math.min(w / width, h / height);
            const dw = width * scale, dh = height * scale;
            ctx.drawImage(bitmap, (w - dw) / 2, (h - dh) / 2, dw, dh);
            const png = canvas.toDataURL('image/png');
            if (!png.startsWith('data:image/png;base64,')) invalid();
            const payload = png.slice(22);
            // The byte limit is divisible by three, so no padding adjustment is needed.
            if (payload.length <= 460800 / 3 * 4) return payload;
        }
        tooLarge();
    } catch (error) {
        if (error.message === 'size') tooLarge();
        invalid();
    } finally {
        bitmap?.close();
    }
}
