"""Apply generated materials as object-level overrides with a scene journal."""


def slot_state(obj, index):
    slot = obj.material_slots[index]
    return slot.link, slot.material


def write_slot(obj, index, link, material):
    slot = obj.material_slots[index]
    slot.link = link
    if link == "OBJECT":
        slot.material = material


def revert(entry):
    write_slot(entry.object, entry.index, entry.link, entry.original)


def apply(settings, replacements, *, append=False):
    initial = len(settings.journal)
    if initial and not append:
        raise ValueError("请先恢复上一批替换，或确认保留其结果")
    if not replacements:
        raise ValueError("当前选择没有对应的生成材质")
    try:
        for obj, index, original, generated in replacements:
            if not obj.is_editable or obj.mode != "OBJECT":
                raise ValueError(f"对象不可编辑或未处于物体模式: {obj.name}")
            link, current = slot_state(obj, index)
            if current != original or generated is None:
                raise ValueError(f"材质槽已变化: {obj.name} [{index}]")
            entry = settings.journal.add()
            entry.object, entry.mesh = obj, obj.data
            entry.index, entry.link = index, link
            entry.original, entry.generated = original, generated
            write_slot(obj, index, "OBJECT", generated)
    except Exception as error:
        rollback_errors = []
        for index in reversed(range(initial, len(settings.journal))):
            entry = settings.journal[index]
            try:
                revert(entry)
            except Exception as rollback_error:
                rollback_errors.append(str(rollback_error))
            else:
                settings.journal.remove(index)
        if rollback_errors:
            raise RuntimeError(f"{error}；回滚失败，保留恢复记录: {'; '.join(rollback_errors)}") from error
        raise
    return len(replacements)


def restore(settings):
    restored, conflicts = 0, []
    for index in reversed(range(len(settings.journal))):
        entry = settings.journal[index]
        obj, slot_index = entry.object, entry.index
        label = f"{obj.name if obj else '对象已删除'} [{slot_index}]"
        try:
            if obj is None or obj.data != entry.mesh or slot_index >= len(obj.material_slots):
                raise ValueError("网格或材质槽已变化")
            current = slot_state(obj, slot_index)
            if current == (entry.link, entry.original):
                pass
            elif current != ("OBJECT", entry.generated):
                raise ValueError("当前材质已经手动更改")
            elif entry.link == "DATA" and obj.data.materials[slot_index] != entry.original:
                raise ValueError("网格共享材质已变化")
            else:
                try:
                    revert(entry)
                except Exception:
                    write_slot(obj, slot_index, *current)
                    raise
        except Exception as error:
            conflicts.append(f"{label}: {error}")
        else:
            settings.journal.remove(index)
            restored += 1
    return restored, conflicts


