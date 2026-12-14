import { useRef, useState } from 'react';
import { formatRupiahDisplay, parseRupiahInput } from '../utils/rupiahInput';

function formatExternalValue(value, maxDecimals) {
    if (value === '' || value === null || value === undefined) return '';
    const num = Number(value);
    if (!Number.isFinite(num) || num <= 0) return '';
    return formatRupiahDisplay(num, { maxDecimals });
}

export default function RupiahInput({
    value,
    onChange,
    maxDecimals = 2,
    placeholder = 'Rp 0',
    className = '',
    style,
    title,
    disabled = false,
    required = false,
    onBlur,
}) {
    const inputRef = useRef(null);
    const [isFocused, setIsFocused] = useState(false);
    const [draftText, setDraftText] = useState('');

    const externalDisplay = formatExternalValue(value, maxDecimals);
    const extNum = Number(value || 0);
    const safeExt = Number.isFinite(extNum) && extNum > 0 ? extNum : 0;
    const { numeric: draftNum } = parseRupiahInput(draftText, { maxDecimals });

    const shownValue = isFocused && Math.abs(draftNum - safeExt) <= 1e-9
        ? draftText
        : externalDisplay;

    const handleChange = (e) => {
        const raw = e.target.value;
        const selEnd = e.target.selectionStart ?? raw.length;
        const tokenCountBeforeCaret = (raw.slice(0, selEnd).match(/[\d,]/g) || []).length;

        const { numeric, display } = parseRupiahInput(raw, { maxDecimals });
        setDraftText(display);
        if (onChange) {
            onChange(numeric);
        }

        requestAnimationFrame(() => {
            const el = inputRef.current;
            if (!el || document.activeElement !== el) return;
            if (!display) {
                el.setSelectionRange(0, 0);
                return;
            }
            let targetPos = display.startsWith('Rp ') ? 3 : 0;
            if (tokenCountBeforeCaret > 0) {
                let seen = 0;
                targetPos = display.length;
                for (let i = 0; i < display.length; i += 1) {
                    if (/[\d,]/.test(display[i])) {
                        seen += 1;
                        if (seen >= tokenCountBeforeCaret) {
                            targetPos = i + 1;
                            break;
                        }
                    }
                }
            }
            el.setSelectionRange(targetPos, targetPos);
        });
    };

    const handleFocus = () => {
        setDraftText(externalDisplay);
        setIsFocused(true);
    };

    const handleBlur = (e) => {
        setIsFocused(false);
        if (onBlur) {
            onBlur(e);
        }
    };

    return (
        <input
            ref={inputRef}
            type="text"
            inputMode="decimal"
            value={shownValue}
            onChange={handleChange}
            onFocus={handleFocus}
            onBlur={handleBlur}
            placeholder={placeholder}
            className={className}
            style={style}
            title={title}
            disabled={disabled}
            required={required}
        />
    );
}
