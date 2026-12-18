export function getSafeNextPath(search) {
    const raw = new URLSearchParams(search || '').get('next') || '/';
    if (!raw.startsWith('/') || raw.startsWith('//')) return '/';
    return raw;
}
