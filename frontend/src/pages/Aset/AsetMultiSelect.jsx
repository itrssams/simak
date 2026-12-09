import React, { useState, useEffect, useRef } from 'react';
import { ChevronDown, Check } from 'lucide-react';
import './Aset.css';

/**
 * Popover multi-select dropdown for Aset status/kelayakan filters.
 */
export default function AsetMultiSelect({
    options = [],
    selected = [],
    onChange,
    placeholder = 'Semua Status',
    title = 'Filter Status (Multi-pilih)',
    countLabel = 'Dipilih',
}) {
    const [open, setOpen] = useState(false);
    const wrapperRef = useRef(null);

    useEffect(() => {
        if (!open) return undefined;
        const handleOutside = (event) => {
            if (wrapperRef.current && !wrapperRef.current.contains(event.target)) {
                setOpen(false);
            }
        };
        document.addEventListener('mousedown', handleOutside);
        return () => document.removeEventListener('mousedown', handleOutside);
    }, [open]);

    const toggleValue = (val) => {
        const next = selected.includes(val)
            ? selected.filter(item => item !== val)
            : [...selected, val];
        onChange(next);
    };

    const summary = selected.length === 0
        ? placeholder
        : selected.length === 1
            ? (options.find(o => o.value === selected[0])?.label || `1 ${countLabel}`)
            : `${selected.length} ${countLabel}`;

    return (
        <div className="aset-multiselect" ref={wrapperRef}>
            <button
                type="button"
                className={`aset-multiselect-trigger ${selected.length > 0 ? 'has-selection' : ''}`}
                onClick={() => setOpen(prev => !prev)}
                aria-expanded={open}
            >
                <span className="aset-multiselect-label">{summary}</span>
                <ChevronDown size={14} className={`aset-multiselect-chevron ${open ? 'open' : ''}`} />
            </button>
            {open && (
                <div className="aset-multiselect-menu">
                    <div className="aset-multiselect-head">
                        <span>{title}</span>
                        {selected.length > 0 && (
                            <button
                                type="button"
                                className="aset-multiselect-clear"
                                onClick={() => onChange([])}
                            >
                                Reset
                            </button>
                        )}
                    </div>
                    {options.map(opt => {
                        const checked = selected.includes(opt.value);
                        return (
                            <button
                                type="button"
                                key={opt.value}
                                className={`aset-multiselect-option ${checked ? 'selected' : ''}`}
                                onClick={() => toggleValue(opt.value)}
                            >
                                <span className={`aset-multiselect-check ${checked ? 'checked' : ''}`}>
                                    {checked && <Check size={11} strokeWidth={3} />}
                                </span>
                                <span>{opt.label}</span>
                            </button>
                        );
                    })}
                </div>
            )}
        </div>
    );
}
