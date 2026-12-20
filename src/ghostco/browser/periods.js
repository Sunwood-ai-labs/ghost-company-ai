function ghostPeriods(agenda) {
    const iso = date => date.toISOString().slice(0, 10);

    function calendarDate(day, mode) {
        if (!['day', 'week', 'month', 'year'].includes(mode)) throw new Error('表示単位が不正です');
        return new Date(agenda.shift(day, 0) + 'T00:00:00Z');
    }

    function range(day, mode) {
        const date = calendarDate(day, mode);
        if (mode === 'day') return {from: day, to: agenda.shift(day, 1)};
        if (mode === 'week') {
            const from = agenda.shift(day, -((date.getUTCDay() + 6) % 7));
            return {from, to: agenda.shift(from, 7)};
        }
        date.setUTCMonth(mode === 'year' ? 0 : date.getUTCMonth(), 1);
        const from = iso(date);
        date.setUTCMonth(date.getUTCMonth() + (mode === 'year' ? 12 : 1));
        return {from, to: iso(date)};
    }

    function move(day, mode, step) {
        if (step !== 1 && step !== -1) throw new Error('移動方向が不正です');
        const date = calendarDate(day, mode);
        if (mode === 'day' || mode === 'week') {
            date.setUTCDate(date.getUTCDate() + step * (mode === 'week' ? 7 : 1));
        } else {
            const original = date.getUTCDate();
            const month = date.getUTCMonth() + step * (mode === 'year' ? 12 : 1);
            date.setUTCMonth(month + 1, 0);
            date.setUTCDate(Math.min(original, date.getUTCDate()));
        }
        const next = iso(date);
        return next < '1900-01-01' ? '1900-01-01' : next > '2100-12-31' ? '2100-12-31' : next;
    }

    function counts(plans, from, to) {
        const occurrences = agenda.occurrences(plans, from, to);
        const dayMs = 86400000;
        const origin = Date.parse(from);
        const days = (Date.parse(to) - origin) / dayMs;
        // Count each occurrence from its first touched day to the exclusive day boundary.
        const changes = new Int32Array(days + 1);
        for (const {start, end} of occurrences) {
            const first = Math.floor((Date.parse(start + 'Z') - origin) / dayMs);
            const until = Math.ceil((Date.parse(end + 'Z') - origin) / dayMs);
            changes[Math.max(0, first)]++;
            changes[Math.min(days, until)]--;
        }
        const result = new Map();
        let active = 0;
        for (let i = 0; i < days; i++) {
            active += changes[i];
            result.set(agenda.shift(from, i), active);
        }
        return result;
    }

    return {range, move, counts};
}
