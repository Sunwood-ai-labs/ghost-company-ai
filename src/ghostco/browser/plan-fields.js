function ghostPlanFields(agenda) {
    // ghostPlans.save increments the revision. Validate a new plan as its first saved version.
    function checked(plan) {
        if (plan.revision !== 0) return agenda.validate(plan);
        return {...agenda.validate({...plan, revision: 1}), revision: 0};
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

    return {create, read, move, draft};
}
