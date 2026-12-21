function ghostPlanFields(agenda) {
    const dayMs = 86400000;

    // ghostPlans.save increments the revision. Validate a new plan as its first saved version.
    function checked(plan) {
        if (plan.revision !== 0) return agenda.validate(plan);
        return {...agenda.validate({...plan, revision: 1}), revision: 0};
    }

    function dayStamp(value) {
        try {
            const day = agenda.shift(value, 0);
            const stamp = day + 'T00:00:00Z';
            const ms = Date.parse(stamp);
            return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 10) === day ? ms : null;
        } catch {
            return null;
        }
    }

    function wallStamp(day, time) {
        const base = dayStamp(day);
        if (base === null || typeof time !== 'string' || !/^\d\d:\d\d$/.test(time)) return null;
        const stamp = day + 'T' + time;
        const ms = Date.parse(stamp + ':00Z');
        return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 16) === stamp ? ms : null;
    }

    function formFields(plan) {
        return {
            title: plan.title,
            kind: plan.kind,
            role: plan.role,
            startDate: plan.start.slice(0, 10),
            endDate: plan.allDay ? agenda.shift(plan.end.slice(0, 10), -1) : plan.end.slice(0, 10),
            startTime: plan.start.slice(11),
            endTime: plan.end.slice(11),
            allDay: plan.allDay,
            repeat: plan.repeat,
            note: plan.note,
            followEnd: true,
        };
    }

    function shiftStart(fields, patch) {
        const next = {...fields, ...patch};
        const oldStart = fields.allDay ? dayStamp(fields.startDate) : wallStamp(fields.startDate, fields.startTime);
        const newStart = next.allDay ? dayStamp(next.startDate) : wallStamp(next.startDate, next.startTime);
        if (oldStart === null || newStart === null) return null;
        if (!fields.followEnd) return next;

        const endDay = fields.allDay ? dayStamp(fields.endDate) : null;
        const oldEnd = fields.allDay ? (endDay === null ? null : endDay + dayMs) :
            wallStamp(fields.endDate, fields.endTime);
        if (oldEnd === null || oldEnd <= oldStart) return null;
        const newEnd = oldEnd + (newStart - oldStart);
        if (next.allDay) {
            next.endDate = new Date(newEnd - dayMs).toISOString().slice(0, 10);
        } else {
            next.endDate = new Date(newEnd).toISOString().slice(0, 10);
            next.endTime = new Date(newEnd).toISOString().slice(11, 16);
        }
        return next;
    }

    function endChanged(fields, patch) {
        const next = {...fields, ...patch};
        const end = next.allDay ? dayStamp(next.endDate) : wallStamp(next.endDate, next.endTime);
        if (end === null) return null;
        if (Object.keys(patch).some(key => patch[key] !== fields[key])) next.followEnd = false;
        return next;
    }

    function create(id, day) {
        const date = agenda.shift(day, 0);
        return {
            id, title: '', kind: 'task', role: 'all', start: date + 'T09:00', end: date + 'T10:00',
            allDay: false, repeat: 'none', note: '', deleted: false, revision: 0,
        };
    }

    function read(previous, fields) {
        const {id, deleted, revision} = previous;
        const {title, kind, role, startDate, endDate, startTime, endTime, allDay, repeat, note} = fields;
        if (!allDay && (typeof startTime !== 'string' || typeof endTime !== 'string')) {
            throw new Error('時刻を入力してください');
        }
        const start = agenda.shift(startDate, 0) + 'T' + (allDay ? '00:00' : startTime);
        const end = agenda.shift(endDate, allDay ? 1 : 0) + 'T' + (allDay ? '00:00' : endTime);
        return checked({id, title, kind, role, start, end, allDay, repeat, note, deleted, revision});
    }

    function move(record, days) {
        const plan = checked(record);
        const shift = stamp => agenda.shift(stamp.slice(0, 10), days) + stamp.slice(10);
        return checked({...plan, start: shift(plan.start), end: shift(plan.end)});
    }

    function draft(record, lang = 'ja') {
        const {title, start} = checked(record);
        const text = title.normalize('NFKC');
        const command = /@|![a-z]|\p{C}|[\u2028\u2029]|(?:^|\s)\/\S/iu;
        const link = /\/\/|\]\s*\(|(?:https?|ftp|mailto|data|javascript):|www\.|[\p{L}\d-]+\.[a-z]{2,}\b|(?:\d{1,3}\.){3}\d{1,3}/iu;
        if (command.test(text) || link.test(text)) {
            throw new Error('件名に制御命令、メンション、URL、制御文字を含む予定は下書きにできません');
        }
        if (lang === "en") return title + " starts on " + start.replace("T", " ") + " JST.";
        return '予定「' + title + '」の開始は ' + start.replace('T', ' ') + ' JST です。';
    }

    return {create, read, move, draft, formFields, shiftStart, endChanged};
}
