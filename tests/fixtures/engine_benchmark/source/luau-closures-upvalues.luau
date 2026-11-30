local function makeCounter(start: number)
    local value = start
    return function(step: number)
        value += step
        return value
    end
end
local counter = makeCounter(10)
return counter(2), counter(3)
