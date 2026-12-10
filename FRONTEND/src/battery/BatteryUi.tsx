import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import { Badge, Empty, Icon } from '../ui';
import type { Tone } from '../ui';

const labels: Record<string, [string, Tone]> = {
    READY: ['Sẵn sàng', 'green'], PUBLISHED: ['Đã công bố', 'green'], ACTIVE: ['Đang dùng', 'green'],
    VALIDATED: ['Đã kiểm tra', 'green'], SUCCESS: ['Thành công', 'green'], SUCCEEDED: ['Hoàn tất', 'green'],
    ACKNOWLEDGED: ['Đã nhận biên nhận', 'green'], FRESH: ['Mới', 'green'], NORMAL: ['Bình thường', 'green'],
    CREATED: ['Chờ phát', 'blue'], RUNNING: ['Đang chạy', 'blue'], VALIDATING: ['Đang kiểm tra', 'blue'],
    SIMULATED: ['Mô phỏng', 'blue'], PUBLIC_DATASET: ['Nguồn công khai', 'violet'], REAL_DEVICE: ['Thiết bị', 'green'],
    COMPLETED: ['Đã phát xong', 'green'], STOP_REQUESTED: ['Đang dừng', 'amber'], STOPPED: ['Đã dừng', 'neutral'],
    OPEN: ['Đang mở', 'amber'], RESOLVED: ['Đã kết thúc', 'green'], PENDING: ['Đang chờ', 'neutral'],
    SENDING: ['Đang gửi', 'blue'], RETRY: ['Chờ gửi lại', 'amber'], STALE: ['Đã cũ', 'amber'],
    SKIPPED: ['Bỏ qua', 'neutral'], MISSING: ['Thiếu dữ liệu', 'neutral'], DRAFT: ['Bản nháp', 'neutral'],
    WARNING: ['Cảnh báo', 'amber'], CRITICAL: ['Mức cao', 'red'],
    INVALID: ['Dữ liệu lỗi', 'red'], ANOMALOUS: ['Bất thường', 'red'], FAILED: ['Thất bại', 'red'],
    REJECTED: ['Từ chối', 'red'], DEAD_LETTER: ['Hết lần thử', 'red'], UNAVAILABLE: ['Gián đoạn', 'red'],
};

export function StateBadge({ value }: { value?: string | null }) {
    if (!value) return <span className="muted">—</span>;
    const [label, tone] = labels[value] ?? [value, 'neutral'];
    return <Badge tone={tone}>{label}</Badge>;
}

export const number = (value?: number | null) => value == null ? '—'
    : new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 3 }).format(value);
export const shortId = (value: string) => value.slice(0, 8);

export function DataTable({ columns, children }: { columns: string[]; children: ReactNode }) {
    return <div className="table-scroll">
        <table className="data-table battery-table">
            <thead><tr>{columns.map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
            <tbody>{children}</tbody>
        </table>
    </div>;
}

export function QueryState({ loading, error, empty }: { loading: boolean; error?: string; empty?: string }) {
    if (loading) return <p className="battery-message" role="status">Đang đọc dữ liệu…</p>;
    if (error) return <p className="battery-message is-error" role="alert">{error}</p>;
    return <Empty title={empty ?? 'Chưa có dữ liệu'} />;
}

export function DetailDialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
    const element = useRef<HTMLDialogElement>(null);
    useEffect(() => {
        element.current?.showModal();
    }, []);
    return <dialog ref={element} className="battery-dialog" aria-label={title} onClose={onClose}>
        <header>
            <h2>{title}</h2>
            <form method="dialog"><button className="icon-button" type="submit" autoFocus aria-label="Đóng chi tiết"><Icon name="x" /></button></form>
        </header>
        <div className="battery-dialog-body">{children}</div>
    </dialog>;
}

export function Facts({ rows }: { rows: [string, ReactNode][] }) {
    return <dl className="battery-facts">{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value ?? '—'}</dd></div>)}</dl>;
}

