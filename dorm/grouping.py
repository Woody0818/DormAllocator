"""指定人员同住；没有固定房号，重叠关系按传递性合并。"""
def normalize_groups(groups,ids):
    parent={s:s for s in ids}
    def root(s):
        if s not in parent: raise ValueError('同住组包含未知学生：'+s)
        while parent[s]!=s: parent[s]=parent[parent[s]];s=parent[s]
        return s
    for group in groups:
        members=list(dict.fromkeys(group))
        if len(members)>4: raise ValueError('必须同住的每组不得超过4人')
        for a in members[1:]: parent[root(a)]=root(members[0])
    merged={}
    for sid in ids: merged.setdefault(root(sid),[]).append(sid)
    result=[sorted(v) for v in merged.values() if len(v)>1]
    if any(len(v)>4 for v in result): raise ValueError('重叠同住组合并后超过4人')
    return sorted(result)
