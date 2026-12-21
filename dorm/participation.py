"""换寝范围三选一；允许参与不等于强制所有人搬动。"""
MODES={'selected':'仅申请人和手选志愿者参与','rooms':'申请人和志愿者原寝室的全部成员参与','all':'全部打乱重组（全体成员参与）'}

def resolve_participation(people,rooms,applicants,spec):
    ids={p['id']:i for i,p in enumerate(people)};seeds=set(applicants)|set(spec.get('volunteers',[]))
    if not seeds<=set(ids): raise ValueError('参与名单含未知成员')
    mode=spec.get('scope_mode','selected')
    if mode not in MODES: raise ValueError('未知参与范围模式')
    seed_rooms={rooms[ids[s]] for s in seeds}
    if mode=='all': pool=set(ids);opened=set(rooms)
    elif mode=='rooms': pool={p['id'] for i,p in enumerate(people) if rooms[i] in seed_rooms};opened=seed_rooms
    else:
        pool=seeds
        # 兼容旧配置曾取消“仅开放寝室”的语义；新版用明确三选一。
        opened=seed_rooms if spec.get('restrict_rooms',True) else set(rooms)
    return dict(mode=mode,participants=sorted(pool),open_rooms=sorted(opened),seed_members=sorted(seeds))
