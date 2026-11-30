local total = 0
for index = 1, 8 do
    if index % 2 == 0 then
        total += index
    elseif index == 5 then
        total -= 1
    end
end
local cursor = 0
while cursor < 3 do
    cursor += 1
end
return total, cursor
