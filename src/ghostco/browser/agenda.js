function ghostAgenda() {
    // Encode Tokyo wall-clock fields as UTC for arithmetic without host DST.
    const dayMs = 86400000;
    const format = ms => new Date(ms).toISOString().slice(0, 16);
    const date = ms => format(ms).slice(0, 10);

    function parse(value, dayOnly = false) {
        const pattern = dayOnly ? /^\d{4}-\d\d-\d\d$/ : /^\d{4}-\d\d-\d\dT\d\d:\d\d$/;
        if (typeof value !== 'string' || !pattern.test(value)) {
            throw new Error('日付または時刻の形式が正しくありません');
        }
        const stamp = dayOnly ? value + 'T00:00' : value;
        const ms = Date.parse(stamp + ':00Z');
        if (!Number.isFinite(ms) || format(ms) !== stamp) {
            throw new Error('実在する日付と時刻を指定してください');
        }
        return ms;
    }

    function period(repeat) {
        return repeat === 'daily' ? dayMs : repeat === 'weekly' ? 7 * dayMs : 0;
    }

    function validate(plan) {
        if (!plan || typeof plan !== 'object' || Array.isArray(plan)) throw new Error('予定が不正です');
        const {id, title, kind, role, start, end, allDay, repeat, note, deleted, revision} = plan;
        if (typeof id !== 'string' || !/^[0-9a-f]{16}$/.test(id)) throw new Error('予定IDが不正です');
        if (typeof title !== 'string' || title.length > 160 || !title.trim() || [...title].length > 80) {
            throw new Error('件名は1〜80文字で入力してください');
        }
        if (typeof note !== 'string' || note.length > 3000 || [...note].length > 1500) {
            throw new Error('メモは1500文字以内で入力してください');
        }
        if (!['task', 'reminder', 'goal'].includes(kind)) throw new Error('種類が不正です');
        if (!['all', 'research', 'dev', 'qa'].includes(role)) throw new Error('担当が不正です');
        if (!['none', 'daily', 'weekly'].includes(repeat)) throw new Error('繰り返しが不正です');
        if (typeof allDay !== 'boolean' || typeof deleted !== 'boolean') throw new Error('終日または削除の指定が不正です');
        if (!Number.isSafeInteger(revision) || revision < 1) throw new Error('版番号は正の整数で指定してください');
        const duration = parse(end) - parse(start);
        if (start < '1900' || end >= '2101') throw new Error('予定は1900年から2100年までです');
        if (duration <= 0) throw new Error('終了は開始より後にしてください');
        if (allDay && (!start.endsWith('T00:00') || !end.endsWith('T00:00'))) {
            throw new Error('終日の開始と終了はともに0時にしてください');
        }
        if (period(repeat) && duration > period(repeat)) throw new Error('次の繰り返しと期間が重なります');
        return {id, title, kind, role, start, end, allDay, repeat, note, deleted, revision};
    }

    function occurrences(plans, fromDay, toDay) {
        const from = parse(fromDay, true);
        const to = parse(toDay, true);
        if (to <= from || to - from > 367 * dayMs) throw new Error('表示期間は1〜367日で指定してください');
        if (!Array.isArray(plans) || plans.length > 100) throw new Error('予定は100件以内で指定してください');
        const result = [];
        for (let i = 0; i < plans.length && i < 100; i++) {
            const plan = validate(plans[i]);
            if (plan.deleted) continue;
            const start = parse(plan.start);
            const end = parse(plan.end);
            const step = period(plan.repeat);
            // Skip directly to the first occurrence whose exclusive end exceeds from.
            const first = step ? Math.max(0, Math.floor((from - end) / step) + 1) : 0;
            // At most one carry-in plus one start per day.
            for (let j = 0; j < 368; j++) {
                const offset = (first + j) * step;
                if (start + offset >= to || end + offset <= from) break;
                result.push({...plan, start: format(start + offset), end: format(end + offset)});
                if (!step) break;
            }
        }
        return result.sort((a, b) => a.start < b.start ? -1 : a.start > b.start ? 1 : 0);
    }

    function grid(day) {
        const month = new Date(parse(day, true));
        month.setUTCDate(1);
        const monday = month.getTime() - ((month.getUTCDay() + 6) % 7) * dayMs;
        return Array.from({length: 42}, (_, i) => date(monday + i * dayMs));
    }

    function shift(day, offsetDays) {
        if (!Number.isSafeInteger(offsetDays)) throw new Error('移動日数は整数で指定してください');
        const ms = parse(day, true) + offsetDays * dayMs;
        // Allow adjacent dates for the first and last month grids.
        if (ms < Date.UTC(1899, 0, 1) || ms >= Date.UTC(2102, 0, 1)) {
            throw new Error('日付の移動範囲が不正です');
        }
        return date(ms);
    }

    function today() {
        return date(Date.now() + 9 * 3600000);
    }

    return {validate, occurrences, grid, shift, today};
}
