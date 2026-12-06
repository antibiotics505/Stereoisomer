"""Independent BinaryWriter wire model for the offline receipt and space tools.

Tags 0/1 use the original explicit target. Compact tags 2/3 and 4/5
preserve the full signature and recover the target from an exact member of
OrderedDefs. A malformed or unknown value cannot be exported as a receipt.
"""
import struct


def uint(value):
    if not 0<=value<=0xFFFFFFFF:
        raise ValueError('Integer is outside the supported 32-bit range')
    result=bytearray()
    while value>=128:
        result.append(128 | (value & 127))
        value >>= 7
    result.append(value)
    return bytes(result)


def read_uint(data, pos):
    value=0
    for shift in range(0,35,7):
        if pos>=len(data):raise ValueError('Truncated 7-bit integer')
        b=data[pos];pos+=1
        if shift==28 and b>15:raise ValueError('7-bit integer overflow')
        value |= (b & 127)<<shift
        if b<128:
            if shift and b==0:raise ValueError('Noncanonical 7-bit integer')
            return value,pos
    raise ValueError('Unterminated 7-bit integer')


def sized(value):
    return uint(len(value))+value


def take_string(data, pos):
    size,pos=read_uint(data,pos)
    if size>0x7FFFFFFF or size>len(data)-pos:raise ValueError('Truncated receipt string')
    field=data[pos:pos+size]
    field.decode('utf-8')
    return field,pos+size


def canonical_receipt(data):
    """Return the exact legacy descriptor or None. Refuse unknown or structurally invalid encodings."""
    if data is None:return None
    if len(data)<33 or data[0]>5:raise ValueError('Unknown or truncated receipt')
    tag=data[0]
    if tag<2:
        pos=33
        for _ in range(4):_,pos=take_string(data,pos)
        if len(data)!=pos+4:raise ValueError('Invalid legacy receipt ending')
        return data
    shape,pos=take_string(data,33)
    defs,pos=take_string(data,pos)
    context,pos=take_string(data,pos)
    word,pos=read_uint(data,pos)
    if tag<4:
        index=member=word
        if index>0x7FFFFFFF:raise ValueError('Slot index overflow')
    else:
        index=(word>>1)^-(word&1)
        member,pos=read_uint(data,pos)
    names=defs.split(b'\n')
    if pos!=len(data) or member>=len(names):raise ValueError('Invalid named target or trailing bytes')
    return bytes([tag&1])+data[1:33]+sized(shape)+sized(defs)+sized(names[member])+sized(context)+struct.pack('<i',index)


def encode(shape, defs, target, context, index, signature, compact=False, supported=True):
    if len(signature)!=32:raise ValueError('Expected a complete SHA-256 signature')
    se,de,ta,ct=(s.encode('utf-8') for s in (shape,defs,target,context))
    prefix=signature+sized(se)+sized(de)
    ti=sized(ta)
    if compact:
        entries=de.split(b'\n')
        if 0<=index<len(entries) and entries[index]==ta:
            tag=2
            suffix=uint(index)
        else:
            try:member=entries.index(ta)
            except ValueError:member=None
            tag=4
            suffix=None if member is None else uint((index<<1)^(index>>31))+uint(member)
        if suffix is not None and len(suffix)<len(ti)+4:
            return bytes([tag | int(supported)])+prefix+sized(ct)+suffix
    return bytes([int(supported)])+prefix+ti+sized(ct)+struct.pack('<i',index)
