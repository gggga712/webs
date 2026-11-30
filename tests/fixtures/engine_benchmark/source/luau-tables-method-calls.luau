local object = { value = 7 }
function object:add(amount: number)
    self.value += amount
    return self.value
end
local values = { 2, 4, 6 }
print(object:add(values[2]), #values)
