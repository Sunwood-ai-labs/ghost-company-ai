function ghostPlans(client, uid, currentUser, validate, department = null) {
    if (department !== null && (typeof department?.id !== 'string' ||
        !/^[a-z0-9]{26}$/.test(department.id) || typeof department.registered !== 'function')) {
        throw new Error('部署の指定が不正です');
    }
    const category = department ? 'gcdept' + department.id : 'ghostco_plan';
    const fields = ['id', 'title', 'kind', 'role', 'start', 'end', 'allDay', 'repeat', 'note', 'deleted', 'revision'];
    let saving = false;

    if (typeof uid !== 'string' || !/^[a-z0-9]{26}$/.test(uid)) {
        throw new Error('利用者IDが不正です');
    }

    function checkUser() {
        let active;
        try {
            active = currentUser();
        } catch {
            throw new Error('ログイン状態を確認できません');
        }
        if (active !== uid) throw new Error('ログインユーザーが変わりました');
    }

    function checked(record, increment = false) {
        try {
            if (!record || typeof record !== 'object' || Array.isArray(record) ||
                Reflect.ownKeys(record).length !== fields.length) throw new Error();
            const plan = {};
            for (const key of fields) {
                const descriptor = Object.getOwnPropertyDescriptor(record, key);
                if (!descriptor || !Object.hasOwn(descriptor, 'value')) throw new Error();
                plan[key] = descriptor.value;
            }
            if (increment) {
                if (!Number.isSafeInteger(plan.revision) || plan.revision < 0) throw new Error();
                plan.revision++;
            }
            return validate(plan);
        } catch {
            throw new Error('予定の入力内容が不正です');
        }
    }

    async function load() {
        checkUser();
        let rows;
        try {
            rows = await client.getUserPreferences(uid);
        } catch {
            throw new Error('予定を読み込めませんでした');
        }
        checkUser();
        if (department) {
            if (await department.registered() !== true) throw new Error('部署の登録を確認できません');
            checkUser();
        }
        const plans = new Map();
        try {
            if (!Array.isArray(rows)) throw new Error();
            for (const row of rows) {
                if (typeof row.category !== 'string') throw new Error();
                if (row.category !== category) continue;
                if (row.user_id !== uid || typeof row.value !== 'string' ||
                    plans.size >= 100 || plans.has(row.name)) throw new Error();
                const plan = checked(JSON.parse(row.value));
                if (plan.id !== row.name) throw new Error();
                plans.set(plan.id, plan);
            }
        } catch {
            throw new Error('保存された予定を確認できませんでした');
        }
        return Array.from(plans.values());
    }

    // Preferences has no atomic compare-and-swap. The lock covers this instance
    // only. A concurrent write between reads can be overwritten without detection.
    async function save(record) {
        if (saving) throw new Error('予定を保存中です');
        saving = true;
        try {
            const next = checked(record, true);
            const plans = await load();
            const previous = plans.find(plan => plan.id === next.id);
            if ((previous?.revision ?? 0) !== next.revision - 1) {
                throw new Error('予定が変更されています。再読み込みしてください');
            }
            if (!previous && plans.length >= 100) throw new Error('削除済みを含め予定は100件までです');

            const value = JSON.stringify(next);
            checkUser();
            try {
                await client.savePreferences(uid, [{user_id: uid, category, name: next.id, value}]);
            } catch {
                throw new Error('保存結果が不明です。再読み込みしてください');
            }
            const after = await load();
            checkUser();
            const saved = after.find(plan => plan.id === next.id);
            if (JSON.stringify(saved) !== value) {
                throw new Error('保存結果が一致しません。再読み込みしてください');
            }
            return saved;
        } finally {
            saving = false;
        }
    }

    return {load, save};
}
