import { useEffect, useId, useState } from 'react';
import { batteryPost } from '../battery/api';

export type Provider = 'mock' | 'google';
export type Place = { place_id: string; display_text: string };
type Suggestions = { provider: Provider; items: Place[] };

export function GoogleMapsAttribution() {
    return <img className="fleet-google-attribution" src="/media/google-maps-attribution.png" width={98} height={18} alt="Google Maps" />;
}

export function PlacePicker({ title, selection, select, provider, csrf }: {
    title: string;
    selection: Place | null;
    select: (place: Place | null) => void;
    provider: Provider;
    csrf: string;
}) {
    const [search, setSearch] = useState(selection?.display_text ?? '');
    const [open, setOpen] = useState(false);
    const [result, setResult] = useState<{ query: string; items: Place[]; error?: string }>();
    const id = useId();
    const query = search.trim();
    const searching = open && !selection && query.length >= 2;

    useEffect(() => {
        if (!searching) return;
        const controller = new AbortController();
        const timer = window.setTimeout(() => {
            batteryPost<Suggestions>('/fleet/places/autocomplete', { query }, csrf, undefined, controller.signal)
                .then((data) => {
                    if (controller.signal.aborted) return;
                    setResult(data.provider === provider
                        ? { query, items: data.items }
                        : { query, items: [], error: 'Nguồn định tuyến đã đổi. Hãy tải lại màn hình.' });
                })
                .catch((error: unknown) => {
                    if (controller.signal.aborted) return;
                    setResult({ query, items: [], error: error instanceof Error ? error.message : 'Tìm địa điểm chưa hoàn tất.' });
                });
        }, 300);
        return () => {
            window.clearTimeout(timer);
            controller.abort();
        };
    }, [query, searching, csrf, provider]);

    const current = result?.query === query ? result : undefined;
    function choose(place: Place) {
        setSearch(place.display_text);
        setOpen(false);
        setResult(undefined);
        select(place);
    }

    return <div className="fleet-place">
        <label className="field" htmlFor={id}>{title}
            <input id={id} value={search} maxLength={selection ? 400 : 100} autoComplete="off"
                onFocus={() => setOpen(true)}
                onKeyDown={(event) => { if (event.key === 'Escape') setOpen(false); }}
                onChange={(event) => {
                    setSearch(event.target.value.slice(0, 100));
                    setOpen(true);
                    setResult(undefined);
                    select(null);
                }}
                placeholder={provider === 'mock' ? 'Tìm trong danh mục mô phỏng' : 'Nhập tên địa điểm ở Việt Nam'}
                aria-controls={searching ? id + '-results' : undefined}
            />
        </label>
        {searching && <div id={id + '-results'} className="fleet-places-results">
            {!current && <small role="status">Đang tìm địa điểm…</small>}
            {current?.error && <small role="alert">{current.error}</small>}
            {current && !current.error && (
                current.items.length > 0
                    ? <ul aria-label={'Gợi ý ' + title.toLocaleLowerCase('vi')}>{current.items.map((item) =>
                        <li key={item.place_id}><button type="button" onClick={() => choose(item)}>{item.display_text}</button></li>
                    )}</ul>
                    : <small role="status">Không tìm thấy địa điểm.</small>
            )}
            {provider === 'google' && <GoogleMapsAttribution />}
        </div>}
    </div>;
}
