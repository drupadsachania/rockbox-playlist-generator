import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import List, Optional

class TagType(IntEnum):
    ARTIST = 0
    ALBUM = 1
    TITLE = 3
    FILENAME = 4

@dataclass
class IndexEntry:
    tag_seek: List[int]
    flag: int
    entry_index: int
    
    @classmethod
    def from_bytes(cls, data: bytes, entry_index: int, tag_count: int = 23) -> 'IndexEntry':
        tag_seek = list(struct.unpack(f'<{tag_count}i', data[:tag_count*4]))
        flag = struct.unpack('<I', data[tag_count*4:tag_count*4+4])[0]
        return cls(tag_seek=tag_seek, flag=flag, entry_index=entry_index)

@dataclass
class TagFileEntry:
    tag_length: int
    idx_id: int
    tag_data: str
    
    @classmethod
    def from_file(cls, file, encoding: str = 'utf-8') -> Optional['TagFileEntry']:
        header = file.read(8)
        if not header or len(header) < 8:
            return None
        tag_length, idx_id = struct.unpack('<II', header)
        if tag_length > 65535 or tag_length == 0:
            return cls(tag_length=0, idx_id=idx_id, tag_data='')
        data_bytes = file.read(tag_length)
        try:
            tag_data = data_bytes.decode(encoding).split('\x00')[0]
        except UnicodeDecodeError:
            tag_data = data_bytes.decode('latin-1', errors='replace').split('\x00')[0]
        return cls(tag_length=tag_length, idx_id=idx_id, tag_data=tag_data)

@dataclass(frozen=True)
class RemoteTrack:
    provider: str
    id: str
    artist: str
    title: str
    duration_ms: int
    album: Optional[str] = None

@dataclass(frozen=True)
class EnrichedMetadata:
    bpm: float
    energy: float
    valence: float
    danceability: float
    acousticness: float
    era: Optional[str] = None

ROCKBOX_DB_DIR = '.rockbox'
DB_IDX_FILE = 'database_idx.tcd'
