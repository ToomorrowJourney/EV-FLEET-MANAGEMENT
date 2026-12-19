import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { getBatteryStatus, nextProgress, progressLabels, vehicleLabels, type BatteryStatus, type Candidate, type Pack, type Shift, type Task, type Trip, type Vehicle } from './domain'
import { Badge, Empty, Icon, PageHeader, Panel, type PageProps } from './ui'
import { FleetDispatch } from './fleet/FleetDispatch'
import './dispatch.css'

const locale = new Intl.DateTimeFormat('vi-VN', {
    day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Ho_Chi_Minh',
})
const clock = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Ho_Chi_Minh' })
const decimal = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 })

function inputDate(timestamp: number) {
    return new Date(timestamp + 7 * 60 * 60 * 1000).toISOString().slice(0, 16)
}

function formTime(data: FormData, key: string) {
    return Date.parse(`${formText(data, key)}:00+07:00`)
}

function formText(data: FormData, key: string) {
    return String(data.get(key) ?? '').trim()
}

function optionalNumber(data: FormData, key: string) {
    const value = formText(data, key)
    return value === '' ? undefined : Number(value)
}

function amount(value: number | undefined, unit: string) {
    return value === undefined ? 'Chưa đủ dữ liệu' : `${decimal.format(value)} ${unit}`
}

function Field({ label, children, wide = false }: { label: string; children: ReactNode; wide?: boolean }) {
    return <label className={`field${wide ? ' dispatch-wide' : ''}`}><span>{label}</span>{children}</label>
}

function RecordForm({ title, close, onSave, children }: { title: string; close: () => void; onSave: (data: FormData) => void; children: ReactNode }) {
    function handleSubmit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault()
        onSave(new FormData(event.currentTarget))
    }

    return <Panel title={title}>
        <form onSubmit={handleSubmit}>
            <div className="form-grid dispatch-form-grid">{children}</div>
            <div className="dispatch-form-actions">
                <button type="button" className="button secondary" onClick={close}>Hủy</button>
                <button type="submit" className="button primary">Lưu thông tin</button>
            </div>
        </form>
    </Panel>
}

function AddButton({ children, onClick }: { children: ReactNode; onClick: () => void }) {
    return <button type="button" className="button primary" onClick={onClick}><Icon name="plus" size={16} />{children}</button>
}

function BackButton({ children, onClick }: { children: ReactNode; onClick: () => void }) {
    return <button type="button" className="button secondary" onClick={onClick}>{children}</button>
}

function RowLink({ children, onClick }: { children: ReactNode; onClick: () => void }) {
    return <button type="button" className="dispatch-row-link" onClick={onClick}>{children}</button>
}

function Search({ value, label, onChange }: { value: string; label: string; onChange: (value: string) => void }) {
    return <label className="dispatch-search">
        <Icon name="search" size={17} />
        <input type="search" aria-label={label} placeholder={label} value={value} onChange={event => onChange(event.target.value)} />
    </label>
}

function matches(query: string, ...terms: string[]) {
    const input = query.trim().toLocaleLowerCase('vi')
    return terms.some(term => term.toLocaleLowerCase('vi').includes(input))
}

function VehicleBadge({ vehicle }: { vehicle: Vehicle }) {
    const tones = { ready: 'green', waiting: 'amber', maintenance: 'violet', restricted: 'red' } as const
    return <Badge tone={tones[vehicle.status]}>{vehicleLabels[vehicle.status]}</Badge>
}

function AssetHistory({ vehicleId, packId, view, navigate }: Pick<PageProps, 'view' | 'navigate'> & { vehicleId?: string; packId?: string }) {
    const links = view.links.filter(link => vehicleId ? link.vehicleId === vehicleId : link.packId === packId).sort((a, b) => b.start - a.start)
    return <Panel title="Lịch sử liên kết xe–pin">
        {links.length === 0 ? <Empty title="Chưa có liên kết" /> : <div className="table-scroll"><table className="data-table">
            <thead><tr><th>{vehicleId ? 'Bộ pin' : 'Phương tiện'}</th><th>Thông tin lắp</th><th>Thông tin tháo</th><th>Phiếu bảo trì</th></tr></thead>
            <tbody>{links.map(link => {
                const page = vehicleId ? 'batteries' : 'vehicles'
                const asset = vehicleId ? view.packs.find(pack => pack.id === link.packId) : view.vehicles.find(vehicle => vehicle.id === link.vehicleId)
                const installer = view.accounts.find(account => account.id === link.actorId)?.name
                const remover = view.accounts.find(account => account.id === link.endActorId)?.name
                const ticketIds = [...new Set([link.ticketId, link.endTicketId].filter((item): item is string => Boolean(item)))]
                return <tr key={link.id}>
                    <td>{asset ? <RowLink onClick={() => navigate(page, asset.id)}>{asset.code}</RowLink> : '—'}</td>
                    <td>{locale.format(link.start)}{installer && <span className="dispatch-subline">{installer}</span>}</td>
                    <td>{link.end === undefined ? <Badge tone="green">Đang gắn</Badge> : <>{locale.format(link.end)}{remover && <span className="dispatch-subline">{remover}</span>}</>}</td>
                    <td>{ticketIds.length ? ticketIds.map(ticketId => <div key={ticketId}><RowLink onClick={() => navigate('maintenance', ticketId)}>{view.tickets.find(item => item.id === ticketId)?.code ?? ticketId}</RowLink></div>) : '—'}</td>
                </tr>
            })}</tbody>
        </table></div>}
    </Panel>
}

function VehicleEditor({ item, close, submit }: { item?: Vehicle; close: () => void; submit: PageProps['submit'] }) {
    return <RecordForm title={item ? 'Cập nhật hồ sơ xe' : 'Thêm phương tiện'} close={close} onSave={data => {
        const saved = submit({ type: 'saveVehicle', vehicle: {
            id: item?.id,
            code: formText(data, 'code'),
            plate: formText(data, 'plate'),
            name: formText(data, 'name'),
            model: formText(data, 'model'),
            location: formText(data, 'location'),
            family: formText(data, 'family'),
            consumption: Number(formText(data, 'consumption')),
            status: item?.status ?? 'ready',
            restrictions: item?.restrictions ?? [],
        } })
        if (saved) close()
    }}>
        <Field label="Mã xe"><input name="code" defaultValue={item?.code} required maxLength={32} /></Field>
        <Field label="Biển số"><input name="plate" defaultValue={item?.plate} required maxLength={18} /></Field>
        <Field label="Tên phương tiện"><input name="name" defaultValue={item?.name} required maxLength={80} /></Field>
        <Field label="Dòng xe"><input name="model" defaultValue={item?.model} required maxLength={80} /></Field>
        <Field label="Nhóm pin tương thích"><input name="family" defaultValue={item?.family} required maxLength={35} /></Field>
        <Field label="Suất tiêu hao tham chiếu (kWh/km)"><input name="consumption" type="number" min="0.001" step="any" defaultValue={item?.consumption} required /></Field>
        <Field label="Điểm đỗ hoặc vùng hoạt động" wide><input name="location" defaultValue={item?.location} required maxLength={100} /></Field>
    </RecordForm>
}

function PackEditor({ item, close, submit }: { item?: Pack; close: () => void; submit: PageProps['submit'] }) {
    return <RecordForm title={item ? 'Cập nhật hồ sơ pin' : 'Thêm bộ pin'} close={close} onSave={data => {
        const saved = submit({ type: 'savePack', pack: {
            id: item?.id,
            code: formText(data, 'code'),
            model: formText(data, 'model'),
            family: formText(data, 'family'),
            nominalKWh: Number(formText(data, 'nominalKWh')),
            fullKWh: optionalNumber(data, 'fullKWh'),
            soh: optionalNumber(data, 'soh'),
            eligible: formText(data, 'eligible') === 'yes',
        } })
        if (saved) close()
    }}>
        <Field label="Mã bộ pin"><input name="code" defaultValue={item?.code} maxLength={32} required /></Field>
        <Field label="Dòng pin"><input name="model" defaultValue={item?.model} maxLength={80} required /></Field>
        <Field label="Nhóm tương thích"><input name="family" defaultValue={item?.family} maxLength={35} required /></Field>
        <Field label="Năng lượng danh định (kWh)"><input name="nominalKWh" type="number" min="0.1" step="0.1" defaultValue={item?.nominalKWh} required /></Field>
        <Field label="Năng lượng toàn dải hiện tại (kWh)"><input name="fullKWh" type="number" min="0.1" step="0.1" defaultValue={item?.fullKWh} /></Field>
        <Field label="SoH (%)"><input name="soh" type="number" min="0" max="100" step="0.1" defaultValue={item?.soh} /></Field>
        <Field label="Điều kiện kỹ thuật"><select name="eligible" defaultValue={item?.eligible === false ? 'no' : 'yes'}>
            <option value="yes">Đủ điều kiện</option><option value="no">Chưa đủ điều kiện</option>
        </select></Field>
    </RecordForm>
}

function Vehicles({ id, view, navigate, submit }: PageProps) {
    const [query, setQuery] = useState('')
    const [editing, setEditing] = useState(false)
    const vehicle = view.vehicles.find(item => item.id === id)
    const link = vehicle && view.links.find(item => item.vehicleId === vehicle.id && item.end === undefined)
    const pack = view.packs.find(item => item.id === link?.packId)
    const records = view.vehicles.filter(item => matches(query, item.code, item.name, item.plate, item.model))

    if (id && !vehicle) return <Empty title="Không tìm thấy phương tiện" description="Hồ sơ không tồn tại hoặc không thuộc phạm vi của bạn." />
    return <div className="dispatch-stack">
        <PageHeader title={vehicle ? vehicle.name : 'Phương tiện'} description={vehicle ? `${vehicle.code} · ${vehicle.plate}` : 'Quản lý hồ sơ phương tiện, pin đang gắn và lịch sử liên kết.'} actions={vehicle
            ? <><BackButton onClick={() => navigate('vehicles')}>Danh sách xe</BackButton><AddButton onClick={() => setEditing(true)}>Sửa hồ sơ</AddButton></>
            : <AddButton onClick={() => setEditing(true)}>Thêm phương tiện</AddButton>} />
        {editing && <VehicleEditor item={vehicle} close={() => setEditing(false)} submit={submit} />}
        {vehicle ? <>
            <Panel title="Thông tin phương tiện" actions={<VehicleBadge vehicle={vehicle} />}>
                <dl className="dispatch-facts">
                    <div><dt>Dòng xe</dt><dd>{vehicle.model}</dd></div>
                    <div><dt>Điểm đỗ hoặc vùng hoạt động</dt><dd>{vehicle.location}</dd></div>
                    <div><dt>Suất tiêu hao tham chiếu</dt><dd>{amount(vehicle.consumption, 'kWh/km')}</dd></div>
                    <div><dt>Nhóm pin</dt><dd>{vehicle.family}</dd></div>
                    <div><dt>Pin đang gắn</dt><dd>{pack ? <RowLink onClick={() => navigate('batteries', pack.id)}>{pack.code}</RowLink> : 'Chưa gắn pin'}</dd></div>
                </dl>
                {vehicle.restrictions.length > 0 && <ul className="dispatch-reasons">{vehicle.restrictions.map(reason => <li key={reason}>{reason}</li>)}</ul>}
            </Panel>
            <AssetHistory vehicleId={vehicle.id} view={view} navigate={navigate} />
        </> : <Panel title="Danh sách phương tiện" actions={<Search value={query} label="Tìm tên, mã xe hoặc biển số" onChange={setQuery} />}>
            {records.length === 0 ? <Empty title="Không tìm thấy phương tiện phù hợp" /> : <div className="table-scroll"><table className="data-table">
                <thead><tr><th>Phương tiện</th><th>Biển số</th><th>Pin đang gắn</th><th>Vùng hoạt động</th><th>Trạng thái</th></tr></thead>
                <tbody>{records.map(item => {
                    const current = view.links.find(candidate => candidate.vehicleId === item.id && candidate.end === undefined)
                    const installed = current && view.packs.find(candidate => candidate.id === current.packId)
                    return <tr key={item.id}>
                        <td><RowLink onClick={() => navigate('vehicles', item.id)}>{item.name}</RowLink><span className="dispatch-subline">{item.code} · {item.model}</span></td>
                        <td>{item.plate}</td><td>{installed?.code ?? 'Chưa gắn'}</td><td>{item.location}</td><td><VehicleBadge vehicle={item} /></td>
                    </tr>
                })}</tbody>
            </table></div>}
        </Panel>}
    </div>
}

function Batteries({ id, view, navigate, submit }: PageProps) {
    const [query, setQuery] = useState('')
    const [editing, setEditing] = useState(false)
    const pack = view.packs.find(item => item.id === id)
    const records = view.packs.filter(item => matches(query, item.code, item.model, item.family))
    if (id && !pack) return <Empty title="Không tìm thấy bộ pin" description="Hồ sơ không tồn tại hoặc không thuộc phạm vi của bạn." />
    return <div className="dispatch-stack">
        <PageHeader title={pack ? pack.code : 'Bộ pin'} description={pack ? pack.model : 'Theo dõi hồ sơ, nhóm tương thích và lịch sử lắp đặt bộ pin.'} actions={pack
            ? <><BackButton onClick={() => navigate('batteries')}>Danh sách pin</BackButton><AddButton onClick={() => setEditing(true)}>Sửa hồ sơ</AddButton></>
            : <AddButton onClick={() => setEditing(true)}>Thêm bộ pin</AddButton>} />
        {editing && <PackEditor item={pack} close={() => setEditing(false)} submit={submit} />}
        {pack ? <>
            <Panel title="Thông tin bộ pin" actions={<Badge tone={pack.eligible ? 'green' : 'amber'}>{pack.eligible ? 'Đủ điều kiện' : 'Chưa đủ điều kiện'}</Badge>}>
                <dl className="dispatch-facts">
                    <div><dt>Nhóm tương thích</dt><dd>{pack.family}</dd></div>
                    <div><dt>Năng lượng danh định</dt><dd>{amount(pack.nominalKWh, 'kWh')}</dd></div>
                    <div><dt>Năng lượng toàn dải hiện tại</dt><dd>{amount(pack.fullKWh, 'kWh')}</dd></div>
                    <div><dt>SoH</dt><dd>{amount(pack.soh, '%')}</dd></div>
                </dl>
            </Panel>
            <AssetHistory packId={pack.id} view={view} navigate={navigate} />
        </> : <Panel title="Danh sách bộ pin" actions={<Search value={query} label="Tìm mã hoặc dòng pin" onChange={setQuery} />}>
            {records.length === 0 ? <Empty title="Không tìm thấy bộ pin phù hợp" /> : <div className="table-scroll"><table className="data-table">
                <thead><tr><th>Bộ pin</th><th>Nhóm tương thích</th><th>Danh định</th><th>SoH hồ sơ</th><th>Xe đang gắn</th><th>Điều kiện</th></tr></thead>
                <tbody>{records.map(item => {
                    const link = view.links.find(candidate => candidate.packId === item.id && candidate.end === undefined)
                    const vehicle = view.vehicles.find(candidate => candidate.id === link?.vehicleId)
                    return <tr key={item.id}>
                        <td><RowLink onClick={() => navigate('batteries', item.id)}>{item.code}</RowLink><span className="dispatch-subline">{item.model}</span></td>
                        <td>{item.family}</td><td>{amount(item.nominalKWh, 'kWh')}</td><td>{amount(item.soh, '%')}</td>
                        <td>{vehicle ? <RowLink onClick={() => navigate('vehicles', vehicle.id)}>{vehicle.code}</RowLink> : 'Chưa gắn xe'}</td>
                        <td><Badge tone={item.eligible ? 'green' : 'amber'}>{item.eligible ? 'Đủ điều kiện' : 'Chưa đủ điều kiện'}</Badge></td>
                    </tr>
                })}</tbody>
            </table></div>}
        </Panel>}
    </div>
}

function TaskEditor({ item, now, close, submit }: { item?: Task; now: number; close: () => void; submit: PageProps['submit'] }) {
    return <RecordForm title={item ? 'Cập nhật nhiệm vụ' : 'Tạo nhiệm vụ vận tải'} close={close} onSave={data => {
        const saved = submit({ type: 'saveTask', task: {
            id: item?.id,
            code: formText(data, 'code'),
            name: formText(data, 'name'),
            pickup: formText(data, 'pickup'),
            dropoff: formText(data, 'dropoff'),
            start: formTime(data, 'start'),
            end: formTime(data, 'end'),
            distanceKm: Number(formText(data, 'distanceKm')),
            serviceMinutes: Number(formText(data, 'serviceMinutes')),
            notes: formText(data, 'notes'),
        } })
        if (saved) close()
    }}>
        <Field label="Mã nhiệm vụ"><input name="code" defaultValue={item?.code} maxLength={32} required /></Field>
        <Field label="Tên nhiệm vụ"><input name="name" defaultValue={item?.name} maxLength={100} required /></Field>
        <Field label="Điểm nhận hàng"><input name="pickup" defaultValue={item?.pickup} maxLength={120} required /></Field>
        <Field label="Điểm giao hàng"><input name="dropoff" defaultValue={item?.dropoff} maxLength={120} required /></Field>
        <Field label="Sớm nhất"><input name="start" type="datetime-local" defaultValue={inputDate(item?.start ?? now + 30 * 60_000)} required /></Field>
        <Field label="Muộn nhất"><input name="end" type="datetime-local" defaultValue={inputDate(item?.end ?? now + 180 * 60_000)} required /></Field>
        <Field label="Quãng đường dự kiến (km)"><input name="distanceKm" type="number" min="0.1" step="0.1" defaultValue={item?.distanceKm} required /></Field>
        <Field label="Thời gian phục vụ dự kiến (phút)"><input name="serviceMinutes" type="number" min="0" step="1" defaultValue={item?.serviceMinutes ?? 15} required /></Field>
        <Field label="Ghi chú tuyến đường" wide><textarea name="notes" rows={3} maxLength={500} defaultValue={item?.notes} /></Field>
    </RecordForm>
}

function Tasks({ id, view, navigate, submit }: PageProps) {
    const [query, setQuery] = useState('')
    const [pendingOnly, setPendingOnly] = useState(false)
    const [editing, setEditing] = useState(false)
    const task = view.tasks.find(item => item.id === id)
    const trip = view.trips.find(item => item.taskId === id)
    const records = view.tasks.filter(item => matches(query, item.code, item.name, item.pickup, item.dropoff)
        && (!pendingOnly || !view.trips.some(candidate => candidate.taskId === item.id)))
    if (id && !task) return <Empty title="Không tìm thấy nhiệm vụ" description="Nhiệm vụ không tồn tại hoặc không thuộc phạm vi của bạn." />
    return <div className="dispatch-stack">
        <PageHeader title={task ? task.name : 'Nhiệm vụ vận tải'} description={task ? task.code : 'Chuẩn bị điểm nhận, điểm giao và khung giờ trước khi lập chuyến.'} actions={task
            ? <><BackButton onClick={() => navigate('tasks')}>Danh sách nhiệm vụ</BackButton>{!trip && <BackButton onClick={() => setEditing(true)}>Sửa nhiệm vụ</BackButton>}{trip
                ? <button className="button primary" onClick={() => navigate('trips', trip.id)}>Xem chuyến</button>
                : <button className="button primary" onClick={() => navigate('dispatch', task.id)}>Lập phương án</button>}</>
            : <AddButton onClick={() => navigate('dispatch')}>Tạo nhiệm vụ</AddButton>} />
        {editing && <TaskEditor item={task} now={view.now} close={() => setEditing(false)} submit={submit} />}
        {task ? <Panel title="Thông tin nhiệm vụ" actions={<Badge tone={trip ? 'green' : 'amber'}>{trip ? 'Đã phân công' : 'Chờ phân công'}</Badge>}>
            <dl className="dispatch-facts">
                <div><dt>Điểm nhận</dt><dd>{task.pickup}</dd></div><div><dt>Điểm giao</dt><dd>{task.dropoff}</dd></div>
                <div><dt>Sớm nhất</dt><dd>{locale.format(task.start)}</dd></div><div><dt>Muộn nhất</dt><dd>{locale.format(task.end)}</dd></div>
                <div><dt>Quãng đường dự kiến</dt><dd>{amount(task.distanceKm, 'km')}</dd></div><div><dt>Thời gian phục vụ</dt><dd>{amount(task.serviceMinutes, 'phút')}</dd></div>
            </dl>
            {task.notes && <p>{task.notes}</p>}
        </Panel> : <Panel title="Nhiệm vụ mô phỏng cục bộ" actions={<div className="dispatch-filter-row">
            <label className="dispatch-checkbox"><input type="checkbox" checked={pendingOnly} onChange={event => setPendingOnly(event.target.checked)} /> Chờ phân công</label>
            <Search value={query} label="Tìm nhiệm vụ hoặc địa điểm" onChange={setQuery} />
        </div>}>
            {records.length === 0 ? <Empty title="Không có nhiệm vụ phù hợp" /> : <div className="table-scroll"><table className="data-table">
                <thead><tr><th>Nhiệm vụ</th><th>Tuyến đường</th><th>Khung thời gian</th><th>Trạng thái</th><th>Thao tác</th></tr></thead>
                <tbody>{records.map(item => {
                    const assigned = view.trips.find(record => record.taskId === item.id)
                    return <tr key={item.id}>
                        <td><RowLink onClick={() => navigate('tasks', item.id)}>{item.name}</RowLink><span className="dispatch-subline">{item.code}</span></td>
                        <td>{item.pickup} → {item.dropoff}</td><td>{locale.format(item.start)}<span className="dispatch-subline">đến {locale.format(item.end)}</span></td>
                        <td><Badge tone={assigned ? 'green' : 'amber'}>{assigned ? 'Đã phân công' : 'Chờ phân công'}</Badge></td>
                        <td><RowLink onClick={() => navigate(assigned ? 'trips' : 'dispatch', assigned?.id ?? item.id)}>{assigned ? 'Xem chuyến' : 'Lập phương án'}</RowLink></td>
                    </tr>
                })}</tbody>
            </table></div>}
        </Panel>}
    </div>
}

function ShiftEditor({ item, view, close, submit }: { item?: Shift; view: PageProps['view']; close: () => void; submit: PageProps['submit'] }) {
    const drivers = view.accounts.filter(account => account.role === 'driver' && (account.active || account.id === item?.driverId))
    return <RecordForm title={item ? 'Cập nhật ca làm việc' : 'Lập ca làm việc'} close={close} onSave={data => {
        const saved = submit({ type: 'saveShift', shift: {
            id: item?.id,
            vehicleId: formText(data, 'vehicleId'),
            driverId: formText(data, 'driverId'),
            start: formTime(data, 'start'),
            end: formTime(data, 'end'),
        } })
        if (saved) close()
    }}>
        <Field label="Phương tiện"><select name="vehicleId" defaultValue={item?.vehicleId ?? ''} required>
            <option value="" disabled>Chọn phương tiện</option>
            {view.vehicles.map(vehicle => <option key={vehicle.id} value={vehicle.id}>{vehicle.code} · {vehicle.name}</option>)}
        </select></Field>
        <Field label="Tài xế"><select name="driverId" defaultValue={item?.driverId ?? ''} required>
            <option value="" disabled>Chọn tài xế</option>
            {drivers.map(driver => <option key={driver.id} value={driver.id}>{driver.name}</option>)}
        </select></Field>
        <Field label="Bắt đầu ca"><input name="start" type="datetime-local" defaultValue={inputDate(item?.start ?? view.now)} required /></Field>
        <Field label="Kết thúc ca"><input name="end" type="datetime-local" defaultValue={inputDate(item?.end ?? view.now + 4 * 60 * 60_000)} required /></Field>
    </RecordForm>
}

function Shifts({ id, view, navigate, submit }: PageProps) {
    const [day, setDay] = useState('')
    const [editing, setEditing] = useState(false)
    const shift = view.shifts.find(item => item.id === id)
    const dayStart = Date.parse(`${day}T00:00:00+07:00`)
    const visible = view.shifts.filter(item => !day || (item.end > dayStart && item.start < dayStart + 86_400_000)).sort((a, b) => a.start - b.start)
    const vehicle = view.vehicles.find(item => item.id === shift?.vehicleId)
    const driver = view.accounts.find(account => account.id === shift?.driverId)
    const trips = view.trips.filter(item => item.shiftId === id).sort((a, b) => a.start - b.start)
    if (id && !shift) return <Empty title="Không tìm thấy ca làm việc" description="Ca không tồn tại hoặc không thuộc phạm vi của bạn." />
    return <div className="dispatch-stack">
        <PageHeader title={shift ? `Ca của ${driver?.name ?? 'tài xế'}` : 'Ca làm việc'} description={shift ? `${locale.format(shift.start)} – ${locale.format(shift.end)}` : 'Theo dõi khoảng sẵn sàng của phương tiện và tài xế.'} actions={shift
            ? <><BackButton onClick={() => navigate('shifts')}>Danh sách ca</BackButton><BackButton onClick={() => setEditing(true)}>Sửa ca</BackButton></>
            : <AddButton onClick={() => setEditing(true)}>Lập ca</AddButton>} />
        {editing && <ShiftEditor item={shift} view={view} close={() => setEditing(false)} submit={submit} />}
        {shift ? <>
            <Panel title="Thông tin ca">
                <dl className="dispatch-facts">
                    <div><dt>Phương tiện</dt><dd>{vehicle ? <RowLink onClick={() => navigate('vehicles', vehicle.id)}>{vehicle.code} · {vehicle.name}</RowLink> : '—'}</dd></div>
                    <div><dt>Tài xế</dt><dd>{driver?.name ?? '—'}</dd></div>
                    <div><dt>Bắt đầu</dt><dd>{locale.format(shift.start)}</dd></div><div><dt>Kết thúc</dt><dd>{locale.format(shift.end)}</dd></div>
                </dl>
            </Panel>
            <Panel title="Các chuyến trong ca">
                {trips.length === 0 ? <Empty title="Ca chưa có chuyến" /> : <div className="table-scroll"><table className="data-table">
                    <thead><tr><th>Chuyến</th><th>Nhiệm vụ</th><th>Khung giờ</th><th>Tiến độ</th></tr></thead>
                    <tbody>{trips.map(trip => <tr key={trip.id}>
                        <td><RowLink onClick={() => navigate('trips', trip.id)}>{trip.code}</RowLink></td>
                        <td>{view.tasks.find(item => item.id === trip.taskId)?.name ?? '—'}</td>
                        <td>{clock.format(trip.start)} – {clock.format(trip.end)}</td><td>{progressLabels[trip.progress]}</td>
                    </tr>)}</tbody>
                </table></div>}
            </Panel>
        </> : <Panel title="Lịch xe và tài xế" actions={<div className="dispatch-filter-row"><label className="dispatch-filter-row"><span>Ngày</span><input aria-label="Lọc lịch theo ngày" type="date" value={day} onChange={event => setDay(event.target.value)} /></label>{day && <BackButton onClick={() => setDay('')}>Tất cả ngày</BackButton>}</div>}>
            {visible.length === 0 ? <Empty title="Không có ca trong khoảng đã chọn" /> : <div className="table-scroll"><table className="data-table">
                <thead><tr><th>Phương tiện</th><th>Tài xế</th><th>Bắt đầu</th><th>Kết thúc</th><th>Chuyến trong ca</th></tr></thead>
                <tbody>{visible.map(item => {
                    const assignedVehicle = view.vehicles.find(record => record.id === item.vehicleId)
                    const assignedDriver = view.accounts.find(record => record.id === item.driverId)
                    return <tr key={item.id}>
                        <td><RowLink onClick={() => navigate('shifts', item.id)}>{assignedVehicle?.name ?? 'Phương tiện'}</RowLink><span className="dispatch-subline">{assignedVehicle?.code}</span></td>
                        <td>{assignedDriver?.name ?? '—'}</td><td>{locale.format(item.start)}</td><td>{locale.format(item.end)}</td>
                        <td>{view.trips.filter(trip => trip.shiftId === item.id).length}</td>
                    </tr>
                })}</tbody>
            </table></div>}
        </Panel>}
    </div>
}

function CandidateTimeline({ candidate }: { candidate: Candidate }) {
    if (candidate.legs.length === 0) return <Empty title="Chưa có lịch trình dự kiến" description="Cần thêm dữ liệu để tính các mốc năng lượng và thời gian." />
    return <div className="table-scroll"><table className="data-table dispatch-timeline">
        <thead><tr><th>Mốc lịch trình</th><th>Giờ dự kiến</th><th>Thời lượng</th><th>Thay đổi</th><th>Năng lượng còn lại</th></tr></thead>
        <tbody>{candidate.legs.map((leg, index) => <tr key={`${leg.at}-${index}`}>
            <td>{leg.name}</td><td>{clock.format(leg.at)}</td><td>{amount(leg.duration, 'phút')}</td>
            <td>{leg.delta > 0 ? '+' : ''}{amount(leg.delta, 'kWh')}</td>
            <td>{leg.kWh !== undefined && leg.kWh < candidate.reserveKWh
                ? <Badge tone="red">{amount(leg.kWh, 'kWh')}</Badge> : amount(leg.kWh, 'kWh')}</td>
        </tr>)}</tbody>
    </table></div>
}

function CandidateFacts({ candidate, children }: { candidate: Candidate; children?: ReactNode }) {
    return <dl className="dispatch-facts dispatch-plan-facts">
        <div><dt>Tiêu thụ dự báo</dt><dd>{amount(candidate.neededKWh, 'kWh')}</dd></div>
        <div><dt>Khả dụng ban đầu</dt><dd>{amount(candidate.availableKWh, 'kWh')}</dd></div>
        <div><dt>Dự trữ tối thiểu</dt><dd>{amount(candidate.reserveKWh, 'kWh')}</dd></div>
        {children}
    </dl>
}

function BatteryFacts({ status }: { status: BatteryStatus }) {
    const long = { healthy: 'Sức khỏe ổn định', degraded: 'Suy giảm', unknown: 'Chưa xác định' } as const
    const short = { normal: 'Chưa thấy bất thường', warning: 'Có dấu hiệu bất thường', unknown: 'Chưa xác định' } as const
    return <>
        <div><dt>SoC · Mẫu hợp lệ gần nhất</dt><dd>{amount(status.sample?.soc, '%')}{status.sample && <span className="dispatch-subline">{locale.format(status.sample.eventAt)}</span>}</dd></div>
        <div><dt>Chất lượng dữ liệu</dt><dd><Badge tone={status.freshness === 'fresh' ? 'green' : status.freshness === 'stale' ? 'amber' : 'neutral'}>{status.freshness === 'fresh' ? 'Còn mới' : status.freshness === 'stale' ? 'Dữ liệu cũ' : 'Chưa đủ dữ liệu'}</Badge>{status.ageMinutes !== undefined && <span className="dispatch-subline">{amount(status.ageMinutes, 'phút')} kể từ lúc đo</span>}</dd></div>
        <div><dt>Sức khỏe dài hạn</dt><dd>{long[status.longStatus]}{status.pack?.soh !== undefined && <span className="dispatch-subline">SoH {amount(status.pack.soh, '%')}</span>}</dd></div>
        <div><dt>Bất thường ngắn hạn</dt><dd>{short[status.shortStatus]}</dd></div>
    </>
}

function Plan({ task, view, navigate, submit, recommend }: Pick<PageProps, 'view' | 'navigate' | 'submit' | 'recommend'> & { task: Task }) {
    const [request, setRequest] = useState<{ candidates: Candidate[]; elapsed: number; at: number }>()
    const [candidateId, setCandidateId] = useState('')
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState('')
    const [confirming, setConfirming] = useState(false)
    const timer = useRef<number | undefined>(undefined)
    const pendingConfirm = useRef<number | undefined>(undefined)
    useEffect(() => () => {
        window.clearTimeout(timer.current)
        window.clearTimeout(pendingConfirm.current)
    }, [])

    function findOptions() {
        if (loading) return
        setLoading(true)
        setError('')
        const start = performance.now()
        timer.current = window.setTimeout(() => {
            try {
                const candidates = recommend(task.id)
                setRequest({ candidates, elapsed: performance.now() - start, at: view.now })
                setCandidateId(candidates.find(item => item.feasible)?.id ?? candidates[0]?.id ?? '')
            } catch (cause) {
                setRequest(undefined)
                setError(cause instanceof Error ? cause.message : 'Không thể lấy gợi ý. Hãy thử lại.')
            } finally {
                setLoading(false)
            }
        }, 0)
    }

    function assign(candidate: Candidate) {
        if (confirming || loading) return
        setConfirming(true)
        pendingConfirm.current = window.setTimeout(() => {
            try {
                const result = submit({ type: 'assign', taskId: task.id, candidateId: candidate.id, expected: candidate })
                if (result?.id) navigate('trips', result.id)
            } finally {
                setConfirming(false)
            }
        }, 0)
    }

    const candidate = request?.candidates.find(item => item.id === candidateId)
    const vehicle = view.vehicles.find(item => item.id === candidate?.vehicleId)
    const driver = view.accounts.find(account => account.id === candidate?.driverId)
    const shift = view.shifts.find(item => item.id === candidate?.shiftId)
    const battery = vehicle ? getBatteryStatus(view, vehicle.id) : undefined
    const feasibleCount = request?.candidates.filter(item => item.feasible).length ?? 0
    const assigned = view.trips.find(item => item.taskId === task.id)

    return <>
        <Panel title="Phương án cho nhiệm vụ" subtitle={`${task.pickup} → ${task.dropoff}`} actions={assigned
            ? <button type="button" className="button primary" onClick={() => navigate('trips', assigned.id)}>Xem chuyến đã giao</button>
            : <button type="button" className="button primary" disabled={loading || confirming} onClick={findOptions}>
                <Icon name="zap" size={16} />{loading ? 'Đang tính phương án…' : request ? 'Tính lại phương án' : 'Yêu cầu gợi ý'}
            </button>}>
            <dl className="dispatch-facts">
                <div><dt>Nhiệm vụ</dt><dd>{task.code} · {task.name}</dd></div>
                <div><dt>Khung nhận và giao</dt><dd>{locale.format(task.start)} – {clock.format(task.end)}</dd></div>
                <div><dt>Quãng đường dự kiến</dt><dd>{amount(task.distanceKm, 'km')}</dd></div>
            </dl>
            {error && <p className="dispatch-error" role="alert">{error}</p>}
        </Panel>
        {request && <div className="dispatch-plan-grid" aria-busy={loading}>
            <Panel title="Các phương án" subtitle={`${feasibleCount} đạt điều kiện · Phản hồi demo ${Math.round(request.elapsed)} ms`}>
                {feasibleCount === 0 && <p className="dispatch-notice" role="status">Chưa tìm được phương án đạt điều kiện trong phạm vi đã xét.{request.candidates.length === 0 && ' Hiện không có ca xe và tài xế giao với khung thời gian của nhiệm vụ.'}</p>}
                <div className="dispatch-options">
                    {request.candidates.map(option => {
                        const optionVehicle = view.vehicles.find(item => item.id === option.vehicleId)
                        const optionDriver = view.accounts.find(item => item.id === option.driverId)
                        return <button key={option.id} type="button" className="dispatch-option" aria-pressed={option.id === candidateId} onClick={() => setCandidateId(option.id)}>
                            <span><strong>{optionVehicle?.code ?? 'Phương tiện'}</strong><Badge tone={option.feasible ? 'green' : 'amber'}>{option.feasible ? 'Khả thi' : 'Không đạt'}</Badge></span>
                            <span className="dispatch-subline">{optionDriver?.name ?? 'Chưa có tài xế'} · {option.chargeStop ? 'Dừng sạc' : 'Đi thẳng'}</span>
                            {option.feasible && <span className="dispatch-subline">{clock.format(option.start)} – {clock.format(option.end)} · {amount(option.neededKWh, 'kWh')}</span>}
                            {!option.feasible && option.reasons[0] && <span className="dispatch-subline">{option.reasons[0]}</span>}
                        </button>
                    })}
                </div>
            </Panel>
            {candidate && <Panel title={candidate.chargeStop ? 'Chi tiết phương án ghé sạc' : 'Chi tiết phương án đi thẳng'} subtitle="Năng lượng dự báo theo suất tiêu hao tham chiếu trong kịch bản demo." actions={<Badge tone={candidate.feasible ? 'green' : 'amber'}>{candidate.feasible ? 'Khả thi khi tính' : 'Không đạt'}</Badge>}>
                <dl className="dispatch-facts">
                    <div><dt>Xe</dt><dd>{vehicle?.name ?? '—'}</dd></div>
                    <div><dt>Tài xế</dt><dd>{driver?.name ?? '—'}</dd></div>
                    <div><dt>Ca làm việc</dt><dd>{shift ? `${clock.format(shift.start)} – ${clock.format(shift.end)}` : '—'}</dd></div>
                    <div><dt>Giờ tính phương án</dt><dd>{locale.format(request.at)}</dd></div>
                    {battery && <BatteryFacts status={battery} />}
                </dl>
                <CandidateFacts candidate={candidate}>
                    {candidate.chargeStop && <div><dt>Điểm dừng sạc giả lập</dt><dd>{candidate.chargeStop.name}<span className="dispatch-subline">{amount(candidate.chargeStop.powerKW, 'kW')} hiệu dụng · Nạp {amount(candidate.chargeKWh, 'kWh')} trong {amount(candidate.chargeMinutes, 'phút')}</span></dd></div>}
                </CandidateFacts>
                {candidate.reasons.length > 0 && <ul className="dispatch-reasons">{candidate.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>}
                <CandidateTimeline candidate={candidate} />
                <div className="dispatch-form-actions">
                    <button type="button" className="button primary" disabled={!candidate.feasible || Boolean(assigned) || loading || confirming} onClick={() => assign(candidate)}>
                        {confirming ? 'Đang xác nhận…' : 'Xác nhận phân công'}
                    </button>
                </div>
            </Panel>}
        </div>}
    </>
}

function Dispatch({ id, view, navigate, submit, recommend }: PageProps) {
    const available = view.tasks.filter(item => !view.trips.some(trip => trip.taskId === item.id))
    const task = view.tasks.find(item => item.id === id)
    if (id && !task) return <Empty title="Không tìm thấy nhiệm vụ" description="Nhiệm vụ không tồn tại hoặc không thuộc phạm vi của bạn." />
    return <div className="dispatch-stack">
        <PageHeader title="Gợi ý điều phối" description="So sánh các phương án theo lịch, tình trạng pin và khả năng đáp ứng từng chặng." />
        <Panel title="Chọn nhiệm vụ">
            <Field label="Nhiệm vụ vận tải"><select value={id ?? ''} onChange={event => navigate('dispatch', event.target.value || undefined)}>
                <option value="">Chọn nhiệm vụ chờ phân công</option>
                {task && !available.includes(task) && <option value={task.id}>{task.code} · {task.name}</option>}
                {available.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
            </select></Field>
            {available.length === 0 && !task && <p className="dispatch-subline">Hiện chưa có nhiệm vụ chờ phân công. <RowLink onClick={() => navigate('tasks')}>Xem nhiệm vụ vận tải</RowLink></p>}
        </Panel>
        {task && <Plan key={task.id} task={task} view={view} navigate={navigate} submit={submit} recommend={recommend} />}
    </div>
}

const nextAction = {
    assigned: 'Xác nhận nhận xe',
    received: 'Bắt đầu chuyến đi',
    enRoute: 'Xác nhận đã đến điểm giao',
    arrived: 'Hoàn thành chuyến',
    completed: '',
} satisfies Record<Trip['progress'], string>

function TripDetail({ trip, view, navigate, submit }: Pick<PageProps, 'view' | 'navigate' | 'submit'> & { trip: Trip }) {
    const vehicle = view.vehicles.find(item => item.id === trip.vehicleId)
    const task = view.tasks.find(item => item.id === trip.taskId)
    const driver = view.accounts.find(item => item.id === trip.driverId)
    const shift = view.shifts.find(item => item.id === trip.shiftId)
    const status = getBatteryStatus(view, trip.vehicleId)
    const next = nextProgress(trip.progress)
    const events = [...trip.events].sort((a, b) => b.at - a.at)
    const canAdvance = view.actor.role === 'driver' && view.actor.id === trip.driverId
    return <div className="dispatch-stack">
        <PageHeader title={task?.name ?? 'Chi tiết chuyến'} description={`${trip.code} · ${locale.format(trip.start)} – ${clock.format(trip.end)}`} actions={<>
            <BackButton onClick={() => navigate('trips')}>Danh sách chuyến</BackButton>
            {canAdvance && next && <button type="button" className="button primary" onClick={() => submit({ type: 'advanceTrip', tripId: trip.id, progress: next })}>{nextAction[trip.progress]}</button>}
        </>} />
        <div className="dispatch-detail-grid">
            <Panel title="Thông tin chuyến" actions={<Badge tone={trip.progress === 'completed' ? 'green' : 'blue'}>{progressLabels[trip.progress]}</Badge>}>
                <dl className="dispatch-facts">
                    <div><dt>Xe</dt><dd>{vehicle ? view.actor.role === 'manager' ? <RowLink onClick={() => navigate('vehicles', vehicle.id)}>{vehicle.code} · {vehicle.plate}</RowLink> : `${vehicle.code} · ${vehicle.plate}` : '—'}</dd></div>
                    <div><dt>Tài xế</dt><dd>{driver?.name ?? '—'}</dd></div>
                    <div><dt>Ca làm việc</dt><dd>{shift ? `${locale.format(shift.start)} – ${clock.format(shift.end)}` : '—'}</dd></div>
                    <div><dt>Điểm nhận</dt><dd>{task?.pickup ?? '—'}</dd></div><div><dt>Điểm giao</dt><dd>{task?.dropoff ?? '—'}</dd></div>
                    {trip.candidate.chargeStop && <div><dt>Điểm sạc dự kiến</dt><dd>{trip.candidate.chargeStop.name}<span className="dispatch-subline">Nạp {amount(trip.candidate.chargeKWh, 'kWh')} · {amount(trip.candidate.chargeMinutes, 'phút')}</span></dd></div>}
                </dl>
            </Panel>
            <Panel title="Pin đang gắn" subtitle={status.pack?.code ?? 'Chưa xác định bộ pin'}>
                <dl className="dispatch-facts"><BatteryFacts status={status} /></dl>
            </Panel>
        </div>
        <Panel title="Lịch trình dự kiến"><CandidateTimeline candidate={trip.candidate} /></Panel>
        <Panel title="Nhật ký tiến độ">
            {events.length === 0 ? <Empty title="Chưa có cập nhật tiến độ" /> : <ul className="dispatch-event-list">
                {events.map((event, index) => <li key={`${event.at}-${index}`}>
                    <span className="dispatch-event-dot" aria-hidden="true" />
                    <div><strong>{event.label}</strong><span className="dispatch-subline">{view.accounts.find(item => item.id === event.actorId)?.name ?? 'Hệ thống'} · {locale.format(event.at)}</span>{event.note && <p>{event.note}</p>}</div>
                </li>)}
            </ul>}
        </Panel>
    </div>
}

function Trips({ id, view, navigate, submit }: PageProps) {
    const selected = view.trips.find(trip => trip.id === id)
    const isDriver = view.actor.role === 'driver'
    const [incompleteOnly, setIncompleteOnly] = useState(false)
    const [day, setDay] = useState('')
    const dayStart = Date.parse(`${day}T00:00:00+07:00`)
    const trips = view.trips.filter(trip => (!incompleteOnly || trip.progress !== 'completed') && (!day || (trip.end > dayStart && trip.start < dayStart + 86_400_000)))
        .sort((a, b) => Number(a.progress === 'completed') - Number(b.progress === 'completed') || b.start - a.start)
    const shifts = view.shifts.filter(shift => !day || (shift.end > dayStart && shift.start < dayStart + 86_400_000)).sort((a, b) => a.start - b.start)
    if (selected) return <TripDetail trip={selected} view={view} navigate={navigate} submit={submit} />
    if (id) return <Empty title="Không tìm thấy chuyến" description="Chuyến không tồn tại hoặc không thuộc phạm vi phân công của bạn." />
    return <div className="dispatch-stack">
        <PageHeader title={isDriver ? 'Ca và chuyến của tôi' : 'Chuyến đi'} description={isDriver ? 'Xem lịch làm việc, nhận xe và cập nhật chuyến được giao.' : 'Theo dõi các chuyến đã phân công và nhật ký tiến độ.'} />
        <Panel title={isDriver ? 'Chuyến được giao' : 'Danh sách chuyến'} actions={<div className="dispatch-filter-row">
            <label className="dispatch-checkbox"><input type="checkbox" checked={incompleteOnly} onChange={event => setIncompleteOnly(event.target.checked)} /> Chưa hoàn thành</label>
            <input type="date" aria-label="Lọc chuyến theo ngày" value={day} onChange={event => setDay(event.target.value)} />
        </div>}>
            {trips.length === 0 ? <Empty title="Không có chuyến trong khoảng đã chọn" /> : <div className="dispatch-trip-list">
                {trips.map(trip => {
                    const task = view.tasks.find(item => item.id === trip.taskId)
                    const vehicle = view.vehicles.find(item => item.id === trip.vehicleId)
                    return <article key={trip.id} className="dispatch-trip-card">
                        <div><span className="dispatch-code">{trip.code}</span><h3><RowLink onClick={() => navigate('trips', trip.id)}>{task?.name ?? 'Chi tiết chuyến'}</RowLink></h3>
                            {task && <p>{task.pickup} → {task.dropoff}</p>}<span className="dispatch-subline">{locale.format(trip.start)} – {clock.format(trip.end)}{vehicle && ` · ${vehicle.code}`}{trip.candidate.chargeStop && ' · Có dừng sạc'}</span>
                        </div>
                        <Badge tone={trip.progress === 'completed' ? 'green' : 'blue'}>{progressLabels[trip.progress]}</Badge>
                    </article>
                })}
            </div>}
        </Panel>
        {isDriver && <Panel title="Ca làm việc của tôi">
            {shifts.length === 0 ? <Empty title="Không có ca trong khoảng đã chọn" /> : <div className="dispatch-trip-list">
                {shifts.map(shift => <article key={shift.id} className="dispatch-trip-card"><div>
                    <strong>{view.vehicles.find(item => item.id === shift.vehicleId)?.name ?? 'Phương tiện được giao'}</strong>
                    <span className="dispatch-subline">{locale.format(shift.start)} – {locale.format(shift.end)}</span>
                </div><Badge tone="neutral">{view.trips.filter(trip => trip.shiftId === shift.id).length} chuyến</Badge></article>)}
            </div>}
        </Panel>}
    </div>
}

export function DispatchPages(props: PageProps) {
    if (props.view.actor.role === 'driver' && props.page === 'trips') return <Trips key={props.id ?? 'all'} {...props} />
    if (props.view.actor.role !== 'manager') return <Empty title="Bạn không có quyền truy cập trang này" />
    switch (props.page) {
        case 'vehicles': return <Vehicles key={props.id ?? 'all'} {...props} />
        case 'batteries': return <Batteries key={props.id ?? 'all'} {...props} />
        case 'tasks': return <Tasks key={props.id ?? 'all'} {...props} />
        case 'shifts': return <Shifts key={props.id ?? 'all'} {...props} />
        case 'dispatch': return props.id ? <Dispatch {...props} /> : <FleetDispatch />
        case 'trips': return <Trips key={props.id ?? 'all'} {...props} />
        default: return <Empty title="Không tìm thấy trang" />
    }
}
