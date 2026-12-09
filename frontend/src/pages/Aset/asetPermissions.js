export function getUserUnitId(user) {
    if (!user) return null;
    if (user.unit && typeof user.unit === 'object') {
        return user.unit.id ?? null;
    }
    return user.unit ?? null;
}

export function getUserUnitName(user) {
    if (!user) return '';
    return user.unit_nama || (user.unit && typeof user.unit === 'object' ? user.unit.nama : '') || '';
}

export function isSuperAdminUser(user) {
    return Boolean(user?.is_superuser);
}

export function isAsetManagerUser(user) {
    if (!user) return false;
    if (user.is_superuser || user.is_aset_admin) return true;
    if (['manajer', 'wakil_direktur', 'direktur'].includes(user.role)) return true;
    const unitName = getUserUnitName(user).toLowerCase();
    return user.role === 'kepala_seksi' && unitName.includes('umum');
}

export function canVerifyAsetUser(user) {
    return Boolean(user?.is_superuser || user?.is_aset_verifikator);
}

export function isFinancialViewerUser(user) {
    return Boolean(isAsetManagerUser(user) || user?.is_akuntansi || user?.is_staff);
}

export function canHandleAsetPerbaikanUser(user) {
    if (!user) return false;
    if (isAsetManagerUser(user) || user?.can_handle_aset_perbaikan) return true;
    const unitName = getUserUnitName(user).toLowerCase();
    return ['ipsrs', 'elektro', 'atem'].some(kw => unitName.includes(kw));
}

export function getAccessibleUnitIds(user) {
    if (!user) return [];
    if (isFinancialViewerUser(user) || canVerifyAsetUser(user) || user.aset_accessible_unit_ids === null) {
        return null;
    }
    if (Array.isArray(user.aset_accessible_unit_ids)) {
        return user.aset_accessible_unit_ids.map(id => Number(id));
    }
    const uid = getUserUnitId(user);
    return uid ? [Number(uid)] : [];
}

export function canAccessAsetUnit(user, unitId) {
    if (!user || unitId === null || unitId === undefined || unitId === '') return false;
    const ids = getAccessibleUnitIds(user);
    return ids === null || ids.includes(Number(unitId));
}
