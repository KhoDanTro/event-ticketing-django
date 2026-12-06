from typing import List, Dict, Any
from .domain import SeatMap, Seat, SeatStatus

class SeatMapMapper:
    """
    Chịu trách nhiệm chuyển đổi dữ liệu giữa:
    1. Persistence Layer (JSON/Database) -> Domain Model (SeatMap)
    2. Domain Model (SeatMap) -> Persistence Layer (JSON/Database)
    
    Giúp Domain (SeatMap) không bị phụ thuộc vào định dạng dữ liệu lưu trữ.
    """

    @staticmethod
    def to_domain(data_list: List[Dict[str, Any]]) -> SeatMap:
        """
        Chuyển danh sách Dict (từ JSON/DB) thành Aggregate Root SeatMap.
        """
        seats = []
        for item in data_list:
            # 1. Xử lý trạng thái (String -> Enum)
            # Nếu không có status, mặc định là AVAILABLE
            status_str = item.get('status', SeatStatus.AVAILABLE.value)
            
            try:
                status_enum = SeatStatus(status_str)
            except ValueError:
                # Fallback an toàn nếu dữ liệu cũ không khớp Enum
                status_enum = SeatStatus.AVAILABLE

            # 2. Khởi tạo Entity Seat
            seats.append(Seat(
                seat_id=str(item['id']), # Đảm bảo ID là string
                row=item['row'],
                number=item['number'],
                category=item['category'],
                status=status_enum
            ))
            
        return SeatMap(seats)

    @staticmethod
    def to_persistence(seat_map: SeatMap) -> List[Dict[str, Any]]:
        """
        Chuyển SeatMap thành danh sách Dict để lưu vào JSONField hoặc gửi qua API.
        """
        # Lưu ý: Việc truy cập _seats (protected) là chấp nhận được ở tầng Infrastructure
        # để tránh việc phải public danh sách ghế ra ngoài Domain Model.
        return [
            {
                "id": seat.id,
                "row": seat.position.row,
                "number": seat.position.number,
                "category": seat.category,
                "status": seat.status.value  # Chuyển Enum -> String
            }
            for seat in seat_map._seats.values()
        ]